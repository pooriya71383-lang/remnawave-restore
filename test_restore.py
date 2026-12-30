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
        cfg = recover.mkstack({},True,True)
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
        self.assertTrue(menu.isascii())
        self.assertNotIn(chr(27), menu)

    def test_theme(self):
        with patch("sys.stdout.isatty",return_value=True), patch.dict("os.environ",{"TERM":"xterm"},clear=True):
            self.assertIn("93;40m", install.paint("test"))
            self.assertIn("30;103m", install.paint("test",True))
            self.assertTrue(install.paint("test").endswith(chr(27)+"[0m"))
