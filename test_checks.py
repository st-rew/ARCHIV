import unittest
from checks import Checks

class SelectionTests(unittest.TestCase):
    def test_large(self):
        pairs = {str(i):dict(a=2*i,b=2*i+1) for i in range(500)}
        c=Checks(); c.set(pairs,[(r,'b') for r in pairs],True)
        self.assertEqual(len(c.file_ids()),500)
        c.set(pairs,[('10','b')],False);self.assertEqual(len(c.cells),499)
        c.set(pairs,[('10','a')],True);self.assertEqual(len(c.cells),500)
        self.assertFalse(c.is_checked(pairs,'10','b'))
        c.clear();c.set(pairs,[(str(i),'a') for i in range(388)],True)
        self.assertEqual(len(c.cells),388)
    def test_shared_path(self):
        p={'0':dict(a=1,b=2),'1':dict(a=2,b=3),'2':dict(a=1,b=4)}
        c=Checks();c.set(p,[('0','b')],True)
        self.assertFalse(c.is_checked(p,'1','a'))
        c.set(p,[('1','a')],True);self.assertEqual(c.file_ids(),{2});self.assertEqual(len(c.cells),2)
        c.set(p,[('0','b')],False);self.assertTrue(c.is_checked(p,'1','a'));self.assertEqual(c.file_ids(),{2})
        c.set(p,[('1','a')],False);self.assertFalse(c.file_ids())
        c.set(p,[(r,'b') for r in p],True);self.assertEqual(c.file_ids(),{2,3,4})
        self.assertTrue(all(not c.is_checked(p,r,'a') for r in p))
        self.assertEqual(c.hidden_ids({'0'}),{3,4})
        c.reconcile({'0':dict(a=2,b=1),'1':p['1'],'2':p['2']});self.assertEqual(c.file_ids(),{3,4})
    def test_four_copies(self):
        p={str(i):dict(a=0,b=i+1) for i in range(3)};c=Checks()
        c.set(p,[(r,'b') for r in p],True);self.assertEqual(c.file_ids(),{1,2,3})
        c.set(p,[('1','b')],False);self.assertEqual(c.file_ids(),{1,3})
        c.set(p,[('0','a')],True);self.assertEqual(c.file_ids(),{0,1,3})
        self.assertFalse(c.is_checked(p,'2','a'))
    def test_filter(self):
        p={'0':dict(a=0,b=1),'1':dict(a=1,b=2)};c=Checks()
        c.set(p,[('0','b'),('1','a')],True);self.assertEqual(c.hidden_ids({'1'}),set())
        c.set(p,[('1','a')],False);self.assertEqual(c.hidden_ids({'1'}),{1})
        c.remove_files({1});self.assertFalse(c.cells)

if __name__=='__main__':unittest.main()
