"""公开测试只使用合成输入，不加载编辑器、联网或读私人工作区。"""
from pathlib import Path
import sys, unittest, json, tempfile, zipfile
from copy import deepcopy

ROOT=Path(__file__).resolve().parents[1]
SCRIPTS=ROOT/'yf-eda/scripts'
sys.path.insert(0,str(SCRIPTS))
sys.path.insert(0,str(SCRIPTS/'moli_vendor'))
from test_sch_pages import PageTests
from check import load
from identity import reconcile
from moli_inventory import scan
from moli_review import grid, difference, rule_report, visible
from archive_names import archive_in, match_signature, BRAND, LEGACY
from moli_lookup import search

class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d=Path(self.tmp.name)
        self.demo=ROOT/'examples'
        self.archive=self.demo/'demo.epru'
        self.pairs=[(self.demo/('page%d.json'%n),self.demo/'demo.enet')for n in [1,2]]
        self.ref=load(self.demo/'pins.json')
    def report(self):return reconcile(self.archive,self.pairs,self.ref)
    def change(self,i,field,mutate):
        key=0 if field=='snapshot' else 1
        data=load(self.pairs[i][key])
        mutate(data)
        path=self.d/f'{i}-{key}.json'
        path.write_text(json.dumps(data),'utf8')
        row=list(self.pairs[i]);row[key]=path
        self.pairs[i]=tuple(row)
    def test_separate_units_one_ref(self):
        report=self.report()
        self.assertEqual(report['identity']['decision'],'身份字段一致')
        self.assertEqual(report['identity']['instances'],2)
        self.assertEqual(report['identity']['references'],1)
        self.assertEqual(report['schematics'][0]['cross'][0]['enetPages'],[1,2])
        self.assertFalse(report['write'])
    def test_duplicate_unit(self):
        replacement=self.archive.read_text('utf8').replace('"partId":"B"','"partId":"A"')
        self.archive=self.d/'repeated.epru'
        self.archive.write_text(replacement,'utf8')
        self.change(1,'snapshot',lambda s:s['state']['parts'][0].update(sub='A'))
        r=self.report()
        self.assertIn('CHECK_REPEATED_OR_BLANK_PART',r['schematics'][0]['issues'][0]['flags'])
        self.assertEqual(r['identity']['decision'],'保留原图，人工复核')
    def test_missing_readback(self):
        self.change(1,'snapshot',lambda s:s['state']['parts'][0].pop('sub'))
        self.assertEqual(self.report()['identity']['missingReadbackParts'],1)
        self.assertNotEqual(self.report()['identity']['decision'],'身份字段一致')
    def test_changed_uid(self):
        for i in [0,1]:
            self.change(i,'enet',lambda e:e['components']['shared']['props'].update({'Unique ID':'other'}))
        self.assertTrue(self.report()['identity']['uidChanges'])
    def test_wrong_page(self):
        self.change(1,'snapshot',lambda s:s['state'].update(page='unrelated'))
        self.assertRaises(ValueError,self.report)
    def test_wrong_part(self):
        self.change(1,'snapshot',lambda s:s['state']['parts'][0].update(sub='A'))
        self.assertRaises(ValueError,self.report)
    def test_mixed_netlists(self):
        self.change(1,'enet',lambda e:e['components']['shared']['props'].update({'Unique ID':'other'}))
        self.assertRaises(ValueError,self.report)
    def test_rewired(self):
        self.change(0,'enet',lambda e:e['components']['shared']['pinInfoMap']['2'].update(net='other'))
        self.assertRaises(ValueError,self.report)
    def test_unknown_missing_reference(self):
        self.ref.pop('U1.1')
        self.assertRaises(ValueError,self.report)
    def test_two_streams(self):
        path=self.d/'multi.epro2'
        with zipfile.ZipFile(path,'w')as z:
            z.write(self.archive,'first.epru');z.write(self.archive,'second.epru')
        self.assertRaises(ValueError,scan,path)
    def test_archives(self):
        legacy=self.d/(LEGACY+'-A.zip');legacy.touch()
        self.assertEqual(archive_in(self.d),legacy)
        new=self.d/'yf-eda-A.zip';new.touch()
        self.assertRaises(ValueError,archive_in,self.d)
        legacy.unlink();self.assertEqual(archive_in(self.d),new)
    def test_exact_legacy_signature_only(self):
        expected=[[100,200,BRAND,17],[15,200,BRAND,12],[100,200,'CLK',10]]
        old=[dict(x=100,y=200,text=LEGACY)]
        self.assertEqual(match_signature(expected,old),[[100,200,LEGACY,17],*expected[1:]])
        self.assertEqual(expected[0][2],BRAND)
    def test_untrusted_docs(self):
        self.assertRaises(ValueError,search,'docs',1,self.archive)

class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.sample=load(ROOT/'examples/grid.json')
    def test_alias_and_discriminator(self):
        r=grid(self.sample,{})
        self.assertEqual(r['matchingSteps'],[2.5,5])
        self.assertEqual(r['setting'],'未确认')
        # 只改变合成坐标，用于检验可区分性，不代表任何客户端实测。
        self.sample['state']['parts'].append(dict(id='probe',ref='X3',x=12.5,y=20,pins=[]))
        self.sample['violations'].append(dict(type='warn',rule='NETOBJECTONGRID',
                                             primitives=[dict(sheet='demo-grid',primitiveId='probe')]))
        self.assertEqual(grid(self.sample,{})['matchingSteps'],[5])
        self.assertRaises(ValueError,grid,self.sample,{},[0])
    def test_repeated_warning(self):
        self.sample['violations']*=2
        self.assertEqual(rule_report(self.sample)['raw'],2)
        self.assertEqual(grid(self.sample,{})['duplicates'],1)
    def test_same_count_different_object(self):
        other=deepcopy(self.sample)
        other['violations'][0]['primitives'][0]['primitiveId']='other'
        delta=difference(self.sample,other)
        self.assertEqual((len(delta['added']),len(delta['removed'])),(1,1))
        self.assertRaises(ValueError,grid,other,{})
    def test_missing_name(self):
        self.sample['state']['flags']=[{'id':'f','kind':'offPageConnector','net':'DATA'}]
        self.assertEqual(len(visible(self.sample)['issues']),1)

if __name__=='__main__':unittest.main()
