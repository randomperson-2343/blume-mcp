"""Synthetic test data only. No device, case or network access."""
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib
import drive_evidence as d
import engine
import documents

def mbr():
    image=bytearray(512*20)
    image[510:512]=b'\x55\xaa'
    struct.pack_into('<B3xII',image,450,7,2,15)
    return image

def gpt():
    image=mbr()
    image[450]=238
    image[512:520]=b'EFI PART'
    struct.pack_into('<I',image,524,92)
    struct.pack_into('<QQQQ',image,536,1,19,3,17)
    image[1024]=1
    struct.pack_into('<QQ',image,1056,5,12)
    struct.pack_into('<QIII',image,584,2,4,128,zlib.crc32(image[1024:1536]))
    struct.pack_into('<I',image,528,zlib.crc32(image[512:604]))
    return image

def executable():
    b=bytearray(512)
    b[0:2]=b'MZ'
    struct.pack_into('<I',b,60,64)
    b[64:68]=b'PE\0\0'
    struct.pack_into('<HH',b,68,0x8664,1)
    struct.pack_into('<H',b,84,240)
    struct.pack_into('<H',b,88,0x20b)
    struct.pack_into('<HHHH',b,128,10,0,2,7)
    struct.pack_into('<II',b,344,20,400)
    return b

def elf():
    b=bytearray(256)
    b[:6]=b'\x7fELF\x02\x01'
    struct.pack_into('<H',b,18,62)
    struct.pack_into('<Q',b,40,64)
    struct.pack_into('<HH',b,58,64,1)
    struct.pack_into('<QQ',b,88,140,30)
    return b

class Drive(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.case=engine.new_case('Synthetic','Which copies match?')
    def load(self,value,sid='D1'):
        path=self.root/(sid+'.json')
        path.write_text(engine.canonical(value))
        source=documents.as_source(path,sid,'Test','Example','Synthetic')
        self.case=engine.apply(self.case,dict(revision=self.case['revision'],sources=[source]))
    def call(self,name,**kw):
        return d.run(name,dict(d.EXAMPLES[name],**kw),[],self.case)
    def test_all(self):
        self.case=engine.apply(self.case,dict(sources=d.demo_sources(),revision=0))
        self.assertEqual(set(d.EXAMPLES),set(d.SPECS))
        for name in d.SPECS: self.assertIsInstance(self.call(name),list)
        self.assertTrue(self.call('digest_check')[0]['recorded_hash_matches'])
        self.assertEqual(self.call('snapshot_delta')[0]['status'],'content_changed')
        self.assertEqual(len(self.call('coverage_gaps')),2)
    @patch.object(d,'guard',return_value=True)
    def test_copy(self,guard):
        p=self.root/'copied'
        p.mkdir()
        a=p/'private-test.pdf'
        a.write_bytes(b'\x89PNG\r\n\x1a\nexample')
        b=p/'second.png'
        b.write_bytes(a.read_bytes())
        before=d.build(p,'tree')
        self.assertNotIn('private-test',json.dumps(before))
        self.load(before)
        self.assertEqual(self.call('duplicates')[0]['count'],2)
        self.assertEqual(self.call('suffix_conflicts')[0]['observed'],'PNG')
        self.assertEqual(self.call('format_breakdown')[0]['bytes'],2*a.stat().st_size)
        self.assertEqual(len([r for r in self.call('timeline') if r['field']=='modified']),2)
        a.rename(p/'alpha.png')
        os.utime(b,(1700000000,1700000000))
        after=d.build(p,'tree')
        after['files'][1]['state']='reported_deleted'
        self.load(after,'D2')
        self.assertEqual(len(self.call('relocations')),1)
        self.assertEqual(len(self.call('reported_deletions',source_id='D2')),1)
        self.assertTrue(any(r['field']=='modified' for r in self.call('metadata_changes')))
        self.assertEqual({r['status'] for r in self.call('snapshot_delta')},{'added','absent'})
        supplemental=dict(id='D3',title='Sample',publisher='Example',origin='Synthetic',date='',url='',text='PNG observation',file_sha256=engine.digest(b.read_bytes()))
        self.case=engine.apply(self.case,dict(revision=2,sources=[supplemental]))
        self.assertEqual(len(self.call('content_reuse')),2)
    @patch.object(d,'guard',return_value=True)
    def test_binary(self,guard):
        a=self.root/'one'
        b=self.root/'two'
        a.write_bytes(executable())
        b.write_bytes(elf())
        self.load(d.build(a,'file'))
        self.load(d.build(b,'file'),'D2')
        self.assertEqual(self.call('file_headers')[0]['image_minor'],7)
        self.assertEqual(self.call('section_layout')[0]['offset'],400)
        self.assertEqual(self.call('section_layout',source_id='D2')[0]['bytes'],30)
        self.assertEqual(self.call('binary_differences')[1]['after']['offset'],140)
        self.assertEqual(d._header(io.BytesIO(b'MZ'),2)[0]['status'],'partial')
        self.assertEqual(d._header(io.BytesIO(b'\x7fELF'),4)[0]['status'],'partial')
    @patch.object(d,'guard',return_value=True)
    def test_image(self,guard):
        f=self.root/'test.img'
        x=mbr()
        struct.pack_into('<B3xII',x,466,7,12,6)
        f.write_bytes(x)
        self.load(d.build(f,'image'))
        self.assertEqual(self.call('partition_conflicts')[0]['overlaps_slot'],1)
        with self.assertRaises(ValueError):self.call('coverage_gaps')
        x=gpt()
        f.write_bytes(x)
        self.load(d.build(f,'image'),'D2')
        self.assertEqual(self.call('partitions',source_id='D2')[0]['table'],'GPT')
        self.assertEqual(self.call('coverage_gaps',source_id='D2')[0]['last'],4)
        for i in (530,1030):
            x=gpt()
            x[i]^=1
            f.write_bytes(x)
            with self.assertRaises(ValueError):d.build(f,'image')
    def test_guard(self):
        with patch.object(d,'guard',side_effect=PermissionError):
            with self.assertRaises(PermissionError): d.build(self.root,'tree')
    @patch.object(d,'guard',return_value=True)
    def test_exclude_links(self,guard):
        f=self.root/'example'
        f.write_bytes(b'x')
        hard=self.root/'other'
        os.link(f,hard)
        with self.assertRaises(ValueError): d.build(f,'file')
        hard.unlink()
        if os.name=='posix':
            link=self.root/'link'
            link.symlink_to(f)
            with self.assertRaises(ValueError): d.build(link,'file')
            with self.assertRaises(ValueError): d.build(self.root,'tree')
            link.unlink()
            fifo=self.root/'pipe'
            os.mkfifo(fifo)
            with self.assertRaises(ValueError): d.build(self.root,'tree')
    def test_invalid_manifest(self):
        bad=json.loads(d.demo_sources()[0]['text'])
        bad['files'][0]['header']['path']='unexpected'
        self.load(bad)
        with self.assertRaises(ValueError): self.call('inventory')

if __name__=='__main__': unittest.main(verbosity=2)
