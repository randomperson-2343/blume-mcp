"""No real device, personal record, external process or network is needed."""
import json
import os
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"toolkit/scripts"))
import mobile_cli as ui
import phone_indicators as ids
import privacy_tools
import public_mcp as mcp


class PhoneReview(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.folder = Path(t.name).resolve()
        for p in (patch('pathlib.Path.home',return_value=self.folder),
                  patch('socket.socket',side_effect=AssertionError("Network")),
                  patch('subprocess.Popen',side_effect=AssertionError("Process"))):
            p.start()
            self.addCleanup(p.stop)
        self.app = "org.example.synthetic"
        self.sha = "c"*64
        self.bundle = self.folder/"local.stix2"
        self.patterns = ["[domain-name:value = 'Example.invalid']", "[app:id = '"+self.app+"']",
                         "[file:hashes.'SHA-256' = '"+self.sha.upper()+"']"]
        self.write(self.patterns + ["[url:value = 'private']"])
        self.package = self.folder/"packages.json"
        self.records = [dict(name=self.app,files=[dict(sha256=self.sha)],installed=True,system=False),
                        dict(name="old.local",files=[dict(sha256=self.sha)],installed=False),
                        dict(name='other.test',files=[])]
        self.package.write_text(json.dumps(self.records))

    def write(self,patterns,**kw):
        self.bundle.write_text(json.dumps(dict(type="bundle",objects=[
            dict(type="indicator",pattern=s,**kw) for s in patterns])))

    def test_hash_and_app_match_counted_once(self):
        data=ui.scan("android_packages", self.package,self.bundle)
        self.assertEqual((data['indicator_matches'],data['uninstalled_matches']),(2,1))
        self.assertEqual((data['indicators_loaded'],data['indicators_skipped']),(2,2))
        self.assertEqual(data['unknown_install_state'],1)
        report=ui.report("android_packages",data)
        self.assertEqual(report["priority"],"priority review")
        for secret in (self.app,self.sha,self.folder.name):
            self.assertNotIn(secret,json.dumps(report))

    def test_unavailable_comparison(self):
        self.package.write_text(json.dumps(self.records[2:]))
        data=ui.scan("android_packages",self.package,self.bundle)
        self.assertEqual(data['indicators_loaded'],1)
        self.assertIn("No APK digests",json.dumps(ui.report("android_packages",data)))
        self.write(self.patterns[2:])
        self.assertRaises(ValueError,ui.scan,"android_packages",self.package,self.bundle)
        self.assertNotIn("indicator_matches",ui.scan("android_packages",self.package))

    def test_ios_exact_domain(self):
        p=self.folder/"phone.ndjson"
        r=dict(type='networkActivity',domain='EXAMPLE.invalid.',hits=4,domainType=1,bundleID=self.app)
        p.write_text('\n'.join(json.dumps(dict(r,domain=h)) for h in (r['domain'],'other.example.invalid')))
        data=ui.scan('ios_report',p,self.bundle)
        self.assertEqual(data['indicator_matches'],1)
        self.assertEqual(data['potential_tracking_domains'],2)
        self.assertNotIn(self.app,json.dumps(ui.report("ios_report",data)))
        self.assertNotIn("indicator_matches",ui.scan("ios_report",p))

    def test_inventory(self):
        p=self.folder/"Info.plist"
        p.write_bytes(plistlib.dumps({"Installed Applications":[self.app]}))
        data=ui.scan("ios_backup",self.folder,self.bundle)
        self.assertEqual((data["installed_apps"],data["indicator_matches"]),(1,1))
        self.assertIn("No threat list",json.dumps(ui.report("ios_backup",ui.scan("ios_backup",p))))

    def test_invalid_bundle(self):
        for kw in (dict(revoked=True),dict(valid_until='2021-01-01T00:00:00Z'),
                   dict(valid_from='2099-01-01T00:00:00Z'),dict(pattern_type='yara')):
            self.write(self.patterns,**kw)
            self.assertRaises(ValueError,ids.load,self.bundle,'ios_backup')
        for bad in ("[app:id = 'example'] OR [app:id = 'foo']","[domain-name:value = '127.0.0.1']",
                    "[domain-name:value = '*.example.invalid']"):
            self.write([bad])
            self.assertRaises(ValueError,ids.load,self.bundle,"ios_report")
        self.bundle.write_text('{"type":"bundle","objects":[],"objects":[]}')
        self.assertRaises(ValueError,ids.load,self.bundle,'ios_backup')

    def test_invalid_packages(self):
        for bad in ([],[{}],[{'name':'invalid'}],[dict(name='org.bad',installed=1)],
                    [dict(name='org.bad',files=[dict(sha256='123')])]):
            self.package.write_text(json.dumps(bad))
            self.assertRaises(ValueError,ui.scan,'android_packages',self.package)
        self.assertRaises(ValueError,ui._local_path,'relative/file')
        self.assertRaises(ValueError,ui._local_path,'//host/share/file')
        self.assertRaises(ValueError,ui._local_path,str(self.folder/'..'/'secret'))

    def test_local_only(self):
        a=ui.scan('android_packages',self.package,self.bundle)
        self.assertIsNone(ui.compare('android_packages',a))
        self.assertFalse((self.folder/'.blume-mobile').exists())
        ui.save('android_packages',a)
        p=self.folder/'.blume-mobile'/'android_packages.json'
        if os.name=='posix':
            self.assertEqual(p.stat().st_mode&0o077,0)
        self.assertEqual(set(json.loads(p.read_bytes())),{'source','counts','date'})
        self.assertNotIn(self.app,p.read_text())
        b=dict(a,indicator_matches=1)
        self.assertEqual(ui.compare('android_packages',b)['changes'],{'indicator_matches':-1})
        self.assertIsNone(ui.compare('ios_report',a))
        ui.save('android_packages',b)
        self.assertRaises(ValueError,ui.save,'../secret',b)
        self.assertRaises(ValueError,ui.save,'android_packages',dict(b,secret=3))
        p.write_text('{"date":"invalid"}')
        self.assertRaises(ValueError,ui.compare,'android_packages',b)

    def test_mobile_protocol(self):
        state={'session':mcp.workspace.empty_case(),'ready':True,'initialized':True}
        def query(**changes):
            args=dict(scope='self',platform='android') | changes
            return mcp.reply(dict(jsonrpc='2.0',id=7,method='tools/call',params=dict(
                name='blume_mobile_review',arguments=args)),state)
        with patch.object(ui,'scan',side_effect=AssertionError('MCP cannot scan')):
            for kw in (dict(path='secret'),dict(platform='windows'),dict(scope="other"),
                       dict(unknown_profile=True),dict(alerts=0,high=1),dict(alerts=True),
                       dict(provider_warning=1),dict(patch_age_days=-1),dict(critical=2**31)):
                r=query(**kw)
                self.assertEqual(r['error']['code'],-32602)
                self.assertNotIn('secret',json.dumps(r))
            for k,v in [('provider_warning','priority_review'),('retaliation_risk','safety_first'),
                        ('unknown_tracker','review')]:
                obj=json.loads(query(**{k:True})['result']['content'][0]['text'])
                self.assertEqual(obj['state'],v)
                self.assertEqual(obj['actions_taken'],[])

    @unittest.skipIf(sys.platform=="win32","Local terminal check")
    def test_invalid_mvt_returns_to_menu(self):
        with patch.dict(os.environ,{},clear=True),patch("os.getuid",return_value=1000), \
             patch("os.geteuid",return_value=1000),patch.object(sys,"stdin"),patch.object(sys,"stdout"), \
             patch.object(sys,"stderr"),patch("builtins.print") as log, \
             patch.object(ui,"choose",side_effect=[ui.SOURCES["ios_mvt"],InterruptedError]), \
             patch.object(ui,"_run",side_effect=ValueError):
            self.assertEqual(ui.main(),0)
            self.assertIn("incomplete",str(log.call_args_list))

    def test_aborted(self):
        with patch('mobile_cli.secret',return_value=str(self.package)),patch('builtins.input',return_value=''), \
             patch('builtins.print'),patch('mobile_cli.scan',side_effect=AssertionError("No approval")):
            ui._run('android_packages')

if __name__ == '__main__':
    unittest.main()
