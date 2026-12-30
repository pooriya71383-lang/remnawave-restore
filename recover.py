#!/usr/bin/env python3
"""Remnawave ZIP recovery, Python 3.10+, Docker Compose v2+. Run with -h."""
import os, sys, json, zipfile, re, secrets, subprocess, argparse, time, socket, hashlib, ipaddress, uuid, shutil
from pathlib import Path
from urllib.request import urlopen
from urllib.error import URLError, HTTPError

ROOT=Path('/opt/rw-recovery')

BASE='opt/remnawave/'
PANEL='remnawave/backend:3.4.11'
SUB='remnawave/subscription-page:8.0.1'
def require(ok,msg):
    if not ok: raise ValueError(msg)
def run(*cmd,data=None,quiet=False):
    p=subprocess.run(cmd,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE if quiet else None,check=False)
    if p.returncode: raise ValueError('Khata: '+' '.join(cmd[:3])+' (exit '+str(p.returncode)+')')
    return p.stdout.decode().strip()
def compose(*args,**kw):
    return run('docker','compose','-p','rwrecover','-f',str(ROOT/'stack.json'),*args,**kw)
def sql(q):
    return compose('exec','-T','db','psql','-X','-qAt','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres',data=q.encode(),quiet=True)
def save(name,s):
    p=ROOT/name
    t=ROOT/(name+'.new')
    t.write_text(s,encoding='utf8')
    t.replace(p)
def env(z,name):
    out={}
    for l in z.read(BASE+name).decode('utf-8-sig').splitlines():
        if re.match('^[A-Z_]+=',l):
            k,v=l.split('=',1)
            out[k]=v.strip().strip('"').strip("'")
    return out
def read_backup(path):
    with zipfile.ZipFile(path) as z:
        dumps=[n for n in z.namelist() if re.fullmatch(r"root/[^/]+[.]sql",n)]
        require(len(dumps)==1,'Faghat yek file SQL dar root/ lazeme')
        DB=dumps[0]
        for n in [DB,BASE+'.env',BASE+'subscription/.env']:
            require(z.namelist().count(n)==1 and z.getinfo(n).file_size<512*1024**2,'File peyda nashod, tekrari ya bozorg ast: '+n)
        e=env(z,'.env'); sub=env(z,'subscription/.env')
        raw=z.read(DB)
    require(e.get('APP_SECRET') and sub.get('REMNAWAVE_API_TOKEN'),'Kelid ya token-e eshterak peyda nashod')
    s=raw.decode()
    require('Dumped from database version 17.' in s[:500] and not re.search(r'^(CREATE DATABASE|\\connect|\\!|\\i )',s,re.M),'Format-e dump dorost nist')
    counts={}; enabled=[]
    for t in ['users','admin','nodes','remnawave_settings','_prisma_migrations']:
        key='COPY public.'+t+' ('
        require(s.count(key)==1,'Sakhtar nashenakhte: '+t)
        block=s.split(key,1)[1].split('\n\\.\n',1)
        require(len(block)==2,'COPY naghes ast')
        head,*rows=block[0].split('\n')
        counts[t]=len(rows)
        if t=='nodes':
            cols=head.split(')')[0].split(', ')
            for row in rows:
                d=dict(zip(cols,row.split('\t')))
                require(d['is_disabled'] in ('t','f'),'Vaziyat-e nod motabar nist')
                if d['is_disabled']=='f': enabled.append(str(uuid.UUID(d['uuid'])))
    require(counts['admin'] and counts['remnawave_settings']==1 and counts['_prisma_migrations']==132,'Noskhe sazgar nist ya admin vojood nadare')
    print('Backup:',counts,'nod-haye faal dar backup:',len(enabled),flush=True)
    return raw,e,sub,counts,enabled
def domain(d):
    require(d and len(d)<254 and re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',d),'Domain ro bedoone protocol vared kon')
    return d
def dns(d,ip):
    ips={x[4][0] for x in socket.getaddrinfo(d,443,0,socket.SOCK_STREAM)}
    require(ips=={ip},'DNS motabegh nist: '+d+' : '+str(ips))
def mkstack(m,live=False,public=False):
    def svc(img,nets):
        return dict(image=img,networks=nets,restart='unless-stopped',logging={'driver':'local'})
    db=svc('postgres:17',['private'])
    db.update(env_file=['db.env'],volumes=['database:/var/lib/postgresql/data'],healthcheck=dict(test=['CMD','pg_isready','-U','postgres'],interval='5s',timeout='4s',retries=25))
    cache=svc('valkey/valkey:8.0.2-alpine',['private'])
    cache.update(healthcheck=dict(test=['CMD','valkey-cli','ping'],interval='5s',timeout='3s',retries=20))
    services={'db':db,'cache':cache}
    panel=svc(PANEL,['private','outbound'] if live else ['private'])
    panel.update(env_file=['panel.env'],depends_on={k:{'condition':'service_healthy'} for k in services})
    services['remnawave']=panel
    if live:
        sub=svc(SUB,['private'])
        sub.update(env_file=['sub.env'],depends_on=['remnawave'])
        services['subscription']=sub
    if public:
        edge=svc('caddy:2-alpine',['edge','private'])
        edge.update(ports=['80:80','443:443'],volumes=['./Caddyfile:/etc/caddy/Caddyfile:ro','tls:/data','config:/config'])
        services['proxy']=edge
    return dict(services=services,networks={'private':{'internal':True},'edge':{},'outbound':{}},volumes={'database':{},'tls':{},'config':{}})
def config(m,live=False,public=False):
    if public:
        rules=''
        if not live:
            rules='    @outside not remote_ip '+m['allow']+' '+m['ip']+'\n    respond @outside 403\n    @subs path /api/sub /api/sub/*\n    respond @subs 404\n'
        def site(d,target,rules=''):
            return d+' {\n'+rules+'    reverse_proxy '+target+' {\n        header_up X-Real-IP {remote_host}\n    }\n}\n'
        save('Caddyfile',site(m['domain'],'remnawave:3000',rules)+(site(m['sub'],'subscription:3010') if live else ''))
    save('stack.json',json.dumps(mkstack(m,live,public),indent=2))
    compose('config','-q')
def write_env(name,d):
    for v in d.values():
        require(not any(x in v for x in "'\r\n\0"),'Meghdar-e namotabar dar '+name)
    save(name,''.join(k+"='"+v+"'\n" for k,v in d.items()))
def database_check(m,offline=True):
    counts=m['counts']
    for t in ['admin','users','nodes']:
        actual=int(sql('SELECT count(*) FROM public.'+t+';'))
        if offline: require(actual==counts[t],'Tedad motabegh nist: '+t)
        else: print(t,actual)
    state=sql('SELECT count(*), count(*) FILTER(WHERE is_disabled),count(*) FILTER(WHERE is_connected OR is_connecting) FROM nodes;')
    print('tedad-e nod | gheyr-e faal | motasel ya dar hale etesal:',state)
    if offline: require(state==f"{counts['nodes']}|{counts['nodes']}|0",'Vaziyat-e nod-ha dorost nist')
    d=m['domain']
    require(sql("SELECT passkey_settings->>'rpId',passkey_settings->>'origin',oauth2_settings#>>'{telegram,frontendDomain}' FROM remnawave_settings;")==d+'|https://'+d+'|'+d,'Domain yeki nist')
def wait_panel():
    for _ in range(45):
        try:
            compose('exec','-T','remnawave','node','-e',"""fetch('http://127.0.0.1:3000/api/auth/status',{headers:{'X-Forwarded-Proto':'https','X-Forwarded-For':'127.0.0.1'}}).then(r=>r.json()).then(j=>process.exit(j.response.isLoginAllowed && j.response.authentication.password.enabled ? 0:1)).catch(()=>process.exit(1))""",quiet=True)
            return
        except ValueError: time.sleep(2)
    raise ValueError('Panel amade nist ya vorood ba ramz faal nist. Log ro bebin.')
def verify(m):
    for _ in range(24):
        try:
            url='https://'+m['domain']+'/auth/login'
            with urlopen(url,timeout=5) as r:
                if r.status==200 and r.url==url:
                    if m['phase']=='live':
                        try: urlopen('https://'+m['sub']+'/',timeout=5).close()
                        except HTTPError as exc:
                            if exc.code not in (403,404): raise
                    print('HTTPS doroste:',url);return
        except (URLError,TimeoutError): pass
        time.sleep(3)
    raise ValueError('HTTPS taeed nashod. DNS, firewall va log-e proxy ro check kon. Servis-ha hazf nashodan.')
def record(m,phase):
    m['phase']=phase
    save('state.json',json.dumps(m,indent=2))
def start(a):
    path=Path(a.zip)
    require(path.stat().st_size<=512*1024**2,'ZIP az 512 MiB bozorgtare')
    import io
    content=path.read_bytes()
    digest=hashlib.sha256(content).hexdigest()
    print('SHA256:',digest)
    raw,e,sub,counts,enabled=read_backup(io.BytesIO(content))
    if a.action=='check':return
    require(a.sha256.lower()==digest,'SHA256 file-e asli ro az computeret vared kon')
    require(not ROOT.exists() and not ROOT.is_symlink(),'Pooshe-ye ghabli mojood ast. Gozine 4 ro bezan.')
    ip=str(ipaddress.IPv4Address(a.ip))
    d=domain(a.domain)
    prod=a.action=='stage'
    sd=domain(a.sub) if prod else ''
    require(d!=sd,'Do domain-e joda lazeme')
    if not prod:
        require(d not in [e.get('PANEL_DOMAIN'),e.get('FRONT_END_DOMAIN'),e.get('SUB_PUBLIC_DOMAIN')],'Domain-e asli baraye test mojaz nist')
        dns(d,ip)
    allow=str(ipaddress.IPv4Address(a.allow)) if not prod else ''
    if not prod and a.shared_test:
        require(not run('docker','ps','-aq','--filter','label=com.docker.compose.project=rwrecover')
                and not run('docker','ps','-aq','--filter','name=rwrecover')
                and not run('docker','network','ls','-q','--filter','name=rwrecover'),'Proje az ghabl vojood dare')
    else:
        require(not run('docker','ps','-aq'),'Az server-e khali estefade kon')
    require(not run('docker','volume','ls','-q','--filter','name=rwrecover'),'Volume az ghabl vojood dare')
    require(not run('ss','-Hlnt','sport = :80 or sport = :443'),'Port-haye 80 va 443 bayad azad bashan')
    require(shutil.disk_usage('/opt').free>5*1024**3,'5 GiB fazaye khali lazeme')
    run('docker','compose','version')
    m=dict(domain=d,ip=ip,sub=sd,mode=a.action,counts=counts,enabled=enabled,allow=allow,sha256=digest)
    for img in [PANEL,'postgres:17','valkey/valkey:8.0.2-alpine','caddy:2-alpine']+([SUB] if prod else []):
        run('docker','pull',img)
    ROOT.mkdir(mode=0o700)
    record(m,'initializing')
    pw=secrets.token_hex(28)
    write_env('db.env',dict(POSTGRES_PASSWORD=pw,POSTGRES_USER='postgres',POSTGRES_DB='postgres'))
    cfg={k:v for k,v in e.items() if k in ['METRICS_PORT','APP_SECRET','BANDWIDTH_USAGE_NOTIFICATIONS_THRESHOLD','NOT_CONNECTED_USERS_NOTIFICATIONS_AFTER_HOURS','EXPIRATION_NOTIFICATIONS','EXPORT_TO_STREAM_MAXLEN','HWID_DEVICE_LIMIT_ENABLED']}
    for k in e:
        if k.endswith('_ENABLED') and k!='HWID_DEVICE_LIMIT_ENABLED':cfg[k]='false'
    cfg.update(APP_PORT='3000',API_INSTANCES='1',DATABASE_URL='postgresql://postgres:'+pw+'@db:5432/postgres',REDIS_HOST='cache',REDIS_PORT='6379',FRONT_END_DOMAIN=d,PANEL_DOMAIN=d,SUB_PUBLIC_DOMAIN=sd or d+'/api/sub',METRICS_USER='metrics',METRICS_PASS=secrets.token_hex(24),WEBHOOK_SECRET_HEADER=secrets.token_hex(24))
    write_env('panel.env',cfg)
    if prod:
        write_env('sub.env',dict(APP_PORT='3010',REMNAWAVE_PANEL_URL='http://remnawave:3000',REMNAWAVE_API_TOKEN=sub['REMNAWAVE_API_TOKEN']))
    config(m)
    compose('up','-d','--wait','db','cache')
    # Only import a trusted pg_dump, inside a fresh isolated database.
    compose('exec','-T','db','psql','-X','-q','-1','-f','-','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres',data=raw,quiet=True)
    require(sql("SELECT password_settings->>'enabled' FROM remnawave_settings;")=='true','Vorood ba ramz dar backup gheyr-e faal ast')
    sql("""BEGIN;
    UPDATE nodes SET is_disabled=true,is_connected=false,is_connecting=false;
    UPDATE remnawave_settings SET
    passkey_settings=passkey_settings || jsonb_build_object('rpId','%s','origin','https://%s','enabled',false),
    oauth2_settings=jsonb_set(oauth2_settings,'{telegram}',COALESCE(oauth2_settings->'telegram','{}'::jsonb) || jsonb_build_object('frontendDomain','%s','enabled',false));
    COMMIT;"""%(d,d,d))
    database_check(m)
    compose('up','-d','remnawave')
    wait_panel()
    database_check(m)
    record(m,'staged' if prod else 'test')
    if not prod:
        config(m,public=True)
        compose('up','-d','proxy')
        verify(m)
    else: print('Panel amade ast. Port-e omoomi baz nist. Ghabl az enteghal, panel ghabli ro khamoosh kon.')
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    sp=p.add_subparsers(dest='action',required=True)
    for name in ['check','test','stage','activate','status','stop','verify']:
        x=sp.add_parser(name)
        if name=='test':x.add_argument('--shared-test',action='store_true',help='Allow unrelated containers after checking host resources and port ownership')
        if name in ['check','test','stage']:x.add_argument('zip')
        if name in ['test','stage']:
            for k in ['domain','ip','sha256','allow' if name=='test' else 'sub']:x.add_argument('--'+k,required=True)
    a=p.parse_args()
    if a.action!='check':
        require(os.name=='posix' and os.geteuid()==0,'Dastresi root lazeme')
        require(not any(os.environ.get(k) for k in ['DOCKER_HOST','DOCKER_CONTEXT','COMPOSE_FILE','COMPOSE_PROFILES']),'Tanzimat-e ezafi Docker ro bardar')
        require(run('docker','context','show')=='default','Docker bayad local va default bashe')
        import fcntl
        lock=open('/run/rw-recovery.lock','w')
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if a.action in ['check','test','stage']:return start(a)
    m=json.loads((ROOT/'state.json').read_text())
    print(m['phase'],m['domain'])
    if a.action=='stop':
        compose('stop')
        print('Servis-ha motavaqef shodan. Data pak nashod.');return
    if a.action=='status':
        print(compose('ps','-a'))
        database_check(m,m['phase'] in ['staged','test']);return
    if a.action=='verify':
        require(m['phase'] in ['test','live'],'Site hanooz montasher nashode')
        wait_panel();database_check(m,m['phase']=='test');verify(m);return
    require(m['mode']=='stage' and m['phase']=='staged','Faghat panel asli dar marhale staged ghabele faal saziye')
    for d in [m['domain'],m['sub']]:dns(d,m['ip'])
    database_check(m);wait_panel()
    print('HATMAN panel ghabli ro khamoosh kon. Backup ghadimi mitone data-ye karbarha ro avaz kone.')
    require(input('Baraye taeed benevis OLD-OFF '+m['domain']+' | Enteghal va faal kardan-e '+str(len(m['enabled']))+' nod > ')=='OLD-OFF '+m['domain'],'Laghv shod.')
    record(m,'switching')
    try:
        compose('stop','remnawave')
        ids=','.join("'"+str(uuid.UUID(x))+"'" for x in m['enabled'])
        if ids:
            require(sql('BEGIN; UPDATE nodes SET is_disabled=false WHERE uuid IN ('+ids+'); SELECT count(*) FROM nodes WHERE NOT is_disabled; COMMIT;')==str(len(m['enabled'])),'Liste nod-ha motabegh nist')
        config(m,live=True,public=True)
        compose('up','-d','remnawave')
        wait_panel()
        compose('up','-d','subscription','proxy')
        record(m,'live')
    except BaseException:
        compose('stop')
        raise
    database_check(m,False)
    verify(m)
    print('Etesal-e nod-ha va yek eshterak-e vaghei ro check kon.')
if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError,zipfile.BadZipFile,EOFError) as err:
        sys.exit('STOP: '+str(err))
