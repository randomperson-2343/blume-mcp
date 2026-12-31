"""Offline synthetic fixtures. Never scan or inspect the host running the tests."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'toolkit/scripts'))
import device_review as d


class Check(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name).resolve()
        self.block=ExitStack()
        self.addCleanup(self.block.close)
        self.block.enter_context(patch('socket.socket',side_effect=AssertionError('no networking')))
        self.child=self.block.enter_context(patch.object(subprocess,'run',side_effect=AssertionError('no programs')))

    def fixture(self,path,data):
        f=self.home/path
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_bytes(data if isinstance(data,bytes) else json.dumps(data).encode())
        return f

    def test_pure(self):
        with patch.object(d,'_checked',side_effect=AssertionError),patch.object(d,'_extensions',side_effect=AssertionError),patch.object(d,'_linux',side_effect=AssertionError):
            out=d.review(d.EXAMPLE)
            self.assertEqual(out['status'],'review')
            self.assertEqual(out['signals'],d.EXAMPLE)
            self.assertEqual(d.review({'history_entries':5,'active_alerts':0})['status'],'review')
            self.assertEqual(d.review({'active_alerts':1})['status'],'alert')
            self.assertEqual(d.review({'reported_idle_load':True})['status'],'review')
            self.assertEqual(d.review({'scan_alert':False})['status'],'no_flag_in_supplied_signals')
            self.assertIn('cannot rule out',json.dumps(out))

    def test_strict_schema(self):
        for bad in ({},[],None,{'foo':'secret'}, {'paths':['private']}, {'defender_enabled':1},
                    {'history_entries':True},{'active_alerts':-1},{'active_alerts':10000},
                    {'reported_idle_load':'yes'}, {'scan_path':'sensitive'}):
            with self.assertRaises(ValueError) as raised:d.review(bad)
            self.assertNotIn('secret',str(raised.exception))
        self.assertIs(d.SCHEMA['additionalProperties'],False)
        self.assertEqual(set(d.SCHEMA['properties']),set(d._FLAGS+d._COUNTS))

    def test_chromium_and_firefox(self):
        pref=Path('.config/google-chrome/Default/Extensions')/('a'*32)
        self.fixture(pref/'1.0_0/manifest.json',{'manifest_version':2,'permissions':['history']})
        self.fixture(pref/'2.0_0/manifest.json',{'name':'private','manifest_version':3,
            'host_permissions':['<all_urls>'],'permissions':['cookies','proxy']})
        self.fixture('.config/google-chrome/Default/History',b'private')
        self.fixture('.config/google-chrome/Default/Cookies',b'private')
        fox=self.home/'.mozilla/firefox/abc123ab.default/extensions'
        fox.mkdir(parents=True)
        with zipfile.ZipFile(fox/'hidden.xpi','w') as archive:
            archive.writestr('manifest.json',json.dumps({'manifest_version':2,'permissions':['tabs','debugger']}))
            archive.writestr('../escape.py','assert False')
        flags=d._extensions(self.home,False)
        self.assertEqual(flags['profiles_checked'],2)
        self.assertEqual(flags['manifests_checked'],2)
        self.assertFalse(flags['extension_review_limited'])
        for k in ['capture_or_debug','cookies_and_broad_sites','proxy_or_native','history_or_tabs','broad_site_access']:
            self.assertEqual(flags[k],1)
        raw=json.dumps(d.review(flags))
        self.assertFalse((fox.parent/'escape.py').exists())
        self.assertTrue(all(k not in raw for k in ('private','hidden.xpi',str(self.home),'abc123ab')))

    def test_optional_permissions_do_not_count_as_active(self):
        flags=d._permissions(json.dumps({'manifest_version':3,'permissions':['activeTab'],
                 'optional_host_permissions':['<all_urls>'],'optional_permissions':['proxy','tabs']}).encode())
        self.assertFalse(any(flags.values()))
        self.assertTrue(d._permissions(b'{"manifest_version":3,"content_scripts":[{"matches":["https://*/*"]}]}')['broad_site_access'])

    def test_windows_roots_and_bad_manifests(self):
        for n in ['Microsoft/Edge','BraveSoftware/Brave-Browser','Google/Chrome']:
            pref=Path('AppData/Local')/n/'User Data/Profile 2/Extensions'
            self.fixture(pref/('a'*32)/'2.0_0/manifest.json',{'manifest_version':3,'permissions':['proxy']})
            self.fixture(pref/('b'*32)/'1_0/manifest.json',b'no')
            self.fixture(pref/('c'*32)/'1_0/manifest.json',b' '*300000)
        flags=d._extensions(self.home,True)
        self.assertEqual(flags['manifests_checked'],3)
        self.assertEqual(flags['proxy_or_native'],3)
        self.assertTrue(flags['extension_review_limited'])

    def test_links_and_unsafe_scan_targets(self):
        root=self.home/'folder'
        file=self.fixture('folder/one',b'only synthetic data')
        outside=self.fixture('other/file',b'outside data')
        try: (root/'other').symlink_to(outside.parent,target_is_directory=True)
        except OSError:self.skipTest('requires local symlink privileges')
        with self.assertRaises(ValueError): d._small_file(root/'other/file',100)
        data,limited=d._scan_list(root)
        self.assertTrue(limited)
        self.assertEqual(data,os.fsencode(file)+b'\n')
        for path in ('/',str(root/'other/file'),'../relative','/sys/module/bogus','/dev/null'):
            self.assertFalse(d._scan(path)['scan_finished'])
        self.child.assert_not_called()

    def test_windows_aggregates(self):
        self.fixture('Windows/System32/WindowsPowerShell/v1.0/powershell.exe',b'not executable')
        shell=self.home/'Windows/System32'
        self.child.side_effect=None
        self.child.return_value.stdout=b'{"active_alerts":1,"miner_labels":1}'
        with patch.dict(os.environ,{'PSModulePath':'private','PATH':'private'},clear=True):
            self.assertEqual(d._windows(shell)['miner_labels'],1)
        args,options=self.child.call_args
        self.assertFalse(options['shell'])
        self.assertNotIn('private',str(options['env']))
        self.assertIn('-NoProfile',args[0])
        self.assertNotIn('Resources',args[0][-1])
        self.child.return_value.stdout=b'{"active_alerts":0,"path":"private"}'
        self.assertEqual(d._windows(shell),{})

    def test_local_entry_gate(self):
        with patch.object(sys.stdin,'isatty',return_value=False),self.assertRaises(PermissionError):
            d.run_local()
        with patch.object(sys.stdin,'isatty',return_value=True),patch.dict(os.environ,{'SSH_TTY':'tty'}),self.assertRaises(PermissionError):
            d.run_local()
        self.child.assert_not_called()

    def test_linux_status_and_explicit_optional_scan(self):
        target=self.fixture('Documents/path with spaces',b'example')
        fake=self.fixture('private-scanner',b'fake')
        fake.chmod(0o700)
        original=d._checked
        def isolated(path,*,trusted=False):
            if str(path).startswith('/var/lib/clamav'):raise FileNotFoundError
            if path==fake:
                self.assertTrue(trusted)
                return fake.lstat()
            self.assertTrue(path.is_relative_to(self.home))
            return original(path)
        with ExitStack() as s:
            s.enter_context(patch.object(d,'_CLAM',fake))
            s.enter_context(patch.object(d,'_checked',side_effect=isolated))
            s.enter_context(patch.object(d,'_small_file',side_effect=[b'2',b'Y',FileNotFoundError()]))
            s.enter_context(patch.object(Path,'home',return_value=self.home))
            s.enter_context(patch.object(sys.stdin,'isatty',return_value=True))
            s.enter_context(patch.object(sys,'platform','linux'))
            s.enter_context(patch.object(os,'getuid',return_value=1000,create=True))
            s.enter_context(patch.object(os,'geteuid',return_value=1000,create=True))
            s.enter_context(patch.dict(os.environ,{},clear=True))
            self.child.side_effect=None
            self.child.return_value.returncode=1
            report=d.run_local(target)
            self.assertTrue(report['signals']['address_randomization'])
            self.assertTrue(report['signals']['apparmor_enabled'])
            self.assertNotIn('selinux_enforcing',report['signals'])
            self.assertEqual(report['status'],'alert')
            self.assertNotIn(str(target),json.dumps(report))
            args,options=self.child.call_args
            self.assertNotIn(str(target),str(args))
            self.assertEqual(options['input'],os.fsencode(target)+b'\n')
            self.assertFalse(options['shell'])
            self.assertEqual(options['stdout'],subprocess.DEVNULL)
            self.assertFalse(any(x.startswith(('--remove','--move','--copy')) for x in args[0]))
            self.child.return_value.returncode=2
            self.assertFalse(d._scan(target)['scan_finished'])
            self.child.side_effect=subprocess.TimeoutExpired('private',1)
            self.assertEqual(d._scan(target),{'scan_finished':False})

    def test_scan_bounds(self):
        for i in range(133):self.fixture('folder/item'+str(i),b'x')
        data,limited=d._scan_list(self.home/'folder')
        self.assertTrue(limited)
        self.assertEqual(len(data.splitlines()),128)


if __name__=='__main__': unittest.main()
