"""Privacy integration and local-only checks. Uses synthetic inputs and disposable homes."""
import json,os,sys,unittest,tempfile,subprocess
from unittest.mock import patch
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'toolkit/scripts'))
import privacy_cli as cli, privacy_tools as tools, public_mcp as bridge
class TestPrivacy(unittest.TestCase):
    def test_protocol_isolation(self):
        state={'session':bridge.workspace.empty_case(),'ready':True,'initialized':True}
        def call(name, args):
            return bridge.reply(dict(id=3,method='tools/call',jsonrpc='2.0',
                             params=dict(name=name,arguments=args)),state)
        with patch('device_review.run_local',side_effect=AssertionError('host IO')), \
             patch('socket.socket',side_effect=AssertionError('network')), \
             patch('subprocess.run',side_effect=AssertionError('subprocess')):
            for name,sample in tools.EXAMPLES.items():
                response=call(name,sample)
                self.assertEqual(json.loads(response['result']['content'][0]['text']), tools.evaluate(name,sample))
                for bad in [None,42,[sample],{},dict(sample,path='secret-PII'),dict(sample,scan_path='secret-PII'),
                            {'scope':'other'},dict(sample,email='secret-PII')]:
                    result=call(name,bad)
                    self.assertEqual(result['error']['code'],-32602)
                    self.assertNotIn('secret-PII',json.dumps(result))
            self.assertIn('error',call('blume_device_review',{'active_alerts':True}))
            self.assertIn('error',call('blume_device_review',{'scan_alert':1}))
            self.assertIn('error',call('blume_privacy_plan',{'scope':'self','category':'secret-PII'}))
            self.assertIn('error',call('blume_run_local',{}))

    def test_ledger(self):
        with tempfile.TemporaryDirectory() as home,patch('pathlib.Path.home',return_value=Path(home)):
            self.assertEqual(cli.records(),[])
            self.assertFalse(list(Path(home).iterdir()))
            row=dict(scope='self',category='broker',first_found='2020-01-01',requested_on='2020-01-02')
            key=cli.save_record(row)
            self.assertTrue(cli.records()[0][2]['due_now'])
            cli.save_record(dict(row,last_clear='2020-02-02',checked_on='2020-02-08',observation='present'),key)
            self.assertEqual(cli.records()[0][2]['state'],'reappeared')
            for changes in [dict(scope='other'),dict(notes='secret-PII'),dict(safety='stalking')]:
                self.assertRaises(ValueError,cli.save_record,row|changes)
            self.assertRaises(ValueError,cli.save_record,row,'../elsewhere')
            self.assertEqual(len(cli.records()),1)
            with patch('builtins.input',side_effect=[key,'5','FORGET']),patch('builtins.print'):
                cli.tracker()
            self.assertEqual(cli.records(),[])

    def test_export(self):
        with tempfile.TemporaryDirectory() as d:
            x=Path(d)/'records.txt'
            x.write_text('alias@example.org ALIAS@example.org\n')
            reply=cli.local_text_matches(x,'alias@example.org')
            self.assertEqual(reply['literal_matches'],2)
            self.assertNotIn('example.org',json.dumps(reply))
            self.assertNotIn(str(x),json.dumps(reply))
            for path in [Path('other.txt'),Path(d)/'secret.exe',Path(d)/'..'/'secret.txt']:
                self.assertRaises(ValueError,cli.local_text_matches,path,'example')
            self.assertRaises(ValueError,cli.local_text_matches,x,'a')
            x.write_bytes(b'x'*(8*1024**2+1))
            self.assertRaises(ValueError,cli.local_text_matches,x,'example')
            if os.name=='posix':
                sym=Path(d)/'linked.txt'
                sym.symlink_to(x)
                self.assertRaises(ValueError,cli.local_text_matches,sym,'example')

    def test_domain_hints(self):
        text = ('https://www.Intelius.com/person/private?phone=123 '
                'https://ussearch.com.invalid/ https://nottruthfinder.com '
                'https://lexisnexis.com@invalid.example/ https://ussearch.com/path '
                'https://example.org/?value=truthfinder.com')
        with patch('socket.socket',side_effect=AssertionError('network')):
            value = cli.broker_hints(text)
        self.assertEqual(value['recognized_domains'],['intelius.com','ussearch.com'])
        self.assertEqual(len(value['official_options']),1)
        self.assertNotIn('private',json.dumps(value))
        self.assertNotIn('123',json.dumps(value))
        self.assertEqual(cli.broker_hints('https://truthfinder.com.evil.org')['recognized_domains'],[])

    def test_no_pipes(self):
        p=subprocess.run(['node',str(BASE/'blume.mjs'),'privacy'],input='3\nCHECK\n',capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertNotIn('signals',p.stdout)

class TestLocalMarker(unittest.TestCase):
    """Synthetic byte fixtures only. No vendor software or external services."""

    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='private-fixture-')
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name).resolve()
        for target in ('socket.socket','subprocess.Popen'):
            guard=patch(target,side_effect=AssertionError('unexpected external operation'))
            guard.start()
            self.addCleanup(guard.stop)

    def check_bytes(self,name,data,expected):
        path=self.home/name
        path.write_bytes(data)
        result=cli.umber_finch_check(path)
        self.assertIs(result['marker_found'],expected)
        report=json.dumps(result)
        for secret in (self.home.name,'private-payload-1375'):
            self.assertNotIn(secret,report)
        self.assertEqual(path.read_bytes(),data)

    def test_archive_marker(self):
        marker=b'umber-finch.bin'
        for offset in (0,65536-1,65536-7,65536-len(marker)+1,65536,131072-5):
            with self.subTest(offset=offset):
                data=b'\xff'*offset+marker+b'\0private-payload-1375'
                self.check_bytes('app.asar',data,True)
        self.check_bytes('app.asar',b'private-payload-1375\x00UmBeR-FiNcH.BiN',True)

    def test_absent_or_incomplete_marker(self):
        for data in (b'private-payload-1375',b'umber-finch.bi',b'umber-finchXbin',
                     b'umber-\x00finch.bin',b'umber-finch'.ljust(65536,b' ')+b'.bin'):
            self.check_bytes('app.asar',data,False)

    def test_direct_file(self):
        self.check_bytes('umber-finch.bin',b'\x00private-payload-1375\xff',True)

    def test_illegal_and_oversize(self):
        file=self.home/'app.asar'
        file.write_bytes(b'umber-finch.bin')
        wrong=self.home/'other.asar'
        wrong.write_bytes(file.read_bytes())
        directory=self.home/'subfolder'/'app.asar'
        directory.mkdir(parents=True)
        for bad in (Path('app.asar'),wrong,directory,directory.parent/'..'/'app.asar'):
            with self.subTest(kind=bad.name):
                self.assertRaises(ValueError,cli.umber_finch_check,bad)
        for name in ('app.asar','umber-finch.bin'):
            target=self.home/name
            target.write_bytes(b'')
            self.assertRaises(ValueError,cli.umber_finch_check,target)
            with target.open('wb') as stream:
                stream.truncate(512*1024**2+1)
            self.assertRaises(ValueError,cli.umber_finch_check,target)

    def test_no_links(self):
        original=self.home/'source'/'app.asar'
        original.parent.mkdir()
        original.write_bytes(b'umber-finch.bin')
        link=self.home/'app.asar'
        folder=self.home/'redirect'
        try:
            link.symlink_to(original)
            folder.symlink_to(original.parent,target_is_directory=True)
        except (OSError,NotImplementedError):
            self.skipTest('symlinks unavailable')
        for bad in (link,folder/'app.asar'):
            self.assertRaises(ValueError,cli.umber_finch_check,bad)


if __name__=='__main__':unittest.main()
