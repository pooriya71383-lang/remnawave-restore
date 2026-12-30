import io
import unittest
import zipfile
from unittest.mock import patch
import recover
import install

def fixture(extra=False):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('opt/remnawave/.env', 'APP_SECRET=synthetic')
        z.writestr('opt/remnawave/subscription/.env', 'REMNAWAVE_API_TOKEN=synthetic')
        s = '-- Dumped from database version 17.12\n'
        for table, count in [('admin',1),('remnawave_settings',1),('users',2),('_prisma_migrations',132)]:
            s += f'COPY public.{table} (id) FROM stdin;\n'+'1\n'*count+'\\.\n'
        s += 'COPY public.nodes (uuid, is_disabled) FROM stdin;\n'
        for i, flag in enumerate(['t','f']):
            s += f'00000000-0000-0000-0000-00000000000{i}\t{flag}\n'
        z.writestr('root/demo.sql',s+'\\.\n')
        if extra:
            z.writestr('root/second.sql',s)
    return out

class Checks(unittest.TestCase):
    def test_nodes(self):
        *_,counts,enabled = recover.read_backup(fixture())
        self.assertEqual(counts['nodes'],2)
        self.assertEqual(enabled,['00000000-0000-0000-0000-000000000001'])

    def test_ambiguous_dump(self):
        with self.assertRaises(ValueError):
            recover.read_backup(fixture(True))

    def test_pre_activation(self):
        for public in (False,True):
            cfg = recover.mkstack({},public=public)
            self.assertTrue(cfg['networks']['private']['internal'])
            self.assertNotIn('subscription',cfg['services'])
            for name in ['remnawave','cache','db']:
                self.assertEqual(cfg['services'][name]['networks'],['private'])
                self.assertNotIn('ports',cfg['services'][name])
            self.assertEqual('proxy' in cfg['services'],public)

    def test_live(self):
        cfg = recover.mkstack({"sub":"sub.example.com"},True,True)
        self.assertIn('outbound',cfg['services']['remnawave']['networks'])
        self.assertIn('subscription',cfg['services'])

    def test_domain(self):
        for value in ['https://a.example.com','a.example.com/path','x.example.com\nbad','a..com']:
            with self.assertRaises(ValueError):
                recover.domain(value)

    def test_menu_default(self):
        with patch('builtins.input',return_value=''):
            self.assertEqual(install.ask('choice','1'),'1')

    def test_docker_present(self):
        with patch('install.shutil.which',return_value='/usr/bin/tool'),patch('install.call') as call:
            install.setup()
            self.assertEqual(call.call_count,2)
            self.assertTrue(all(c.args[0]=='docker' for c in call.call_args_list))
    
    def test_poori(self):
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            install.menu()
            menu = out.getvalue()
        self.assertIn("poori", menu)
        self.assertNotIn("test",menu.lower())
        self.assertTrue(menu.isascii())
        self.assertNotIn(chr(27), menu)

    def test_theme(self):
        with patch("sys.stdout.isatty",return_value=True), patch.dict("os.environ",{"TERM":"xterm"},clear=True):
            self.assertIn("93;40m", install.paint("test"))
            self.assertIn("30;103m", install.paint("test",True))
            self.assertTrue(install.paint("test").endswith(chr(27)+"[0m"))

    def test_panel_only(self):
        self.assertNotIn("subscription",recover.mkstack({},True,True)["services"])

    def test_install(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from pathlib import Path
        import hashlib, json
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/"data"
            path=Path(tmp)/"backup.zip"
            path.write_bytes(fixture().getvalue())
            args=SimpleNamespace(zip=path,action="install",sub="",domain="panel.example.com",
                ip="192.0.2.1",sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            with (patch.object(recover,"ROOT",root),patch.object(recover,"dns"),
                  patch.object(recover,"run",return_value=""),
                  patch.object(recover.shutil,"disk_usage",return_value=SimpleNamespace(free=10**11)),
                  patch.object(recover,"compose") as compose,patch.object(recover,"sql",return_value="true") as sql,
                  patch.object(recover,"database_check"),patch.object(recover,"wait_panel"),
                  patch.object(recover,"verify") as verify):
                recover.start(args)
                verify.assert_called_once()
                self.assertIn("is_disabled=true",sql.call_args.args[0])
                self.assertEqual(json.loads((root/"state.json").read_text())["phase"],"installed")
                stack=json.loads((root/"stack.json").read_text())
                self.assertIn("proxy",stack["services"])
                self.assertEqual(stack["services"]["remnawave"]["networks"],["private"])
                self.assertIn("panel.example.com",(root/"Caddyfile").read_text())
                with self.assertRaises(ValueError):
                    recover.start(args)

    def test_choice(self):
        with patch("builtins.input",side_effect=["", "2"]):
            self.assertEqual(install.choose(),"2")

    def test_new_panel(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from pathlib import Path
        import json
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/"data"
            args=SimpleNamespace(action="fresh",domain="panel.example.com",ip="192.0.2.1",allow="192.0.2.2")
            with (patch.object(recover,"ROOT",root),patch.object(recover,"dns"),
                  patch.object(recover,"run",return_value=""),
                  patch.object(recover.shutil,"disk_usage",return_value=SimpleNamespace(free=10**11)),
                  patch.object(recover,"compose"),patch.object(recover,"sql") as sql,
                  patch.object(recover,"wait_panel"),patch.object(recover,"verify")):
                recover.start(args)
                sql.assert_not_called()
                state=json.loads((root/"state.json").read_text())
                self.assertEqual(state["phase"],"registration")
                self.assertIn("remote_ip 192.0.2.2",(root/"Caddyfile").read_text())
                recover.config(state,live=True,public=True)
                self.assertNotIn("remote_ip",(root/"Caddyfile").read_text())
