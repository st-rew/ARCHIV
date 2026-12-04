import unittest
from grouping import make_groups,compare,FileChecks

def entry(i,size,dur=0):
    return dict(path=str(i),kind='Video' if dur else 'Foto',size=size,w=10,h=10,duration=dur)
def edge(a,b,k='Exakt'):
    return dict(a=a,b=b,kind=k,score=100,offset_a=0,offset_b=5,span=5)

class GroupTests(unittest.TestCase):
    def test_five_exact(self):
        d=dict(entries=[entry(i,100) for i in range(5)],pairs=[edge(i,j) for i in range(5) for j in range(i+1,5)])
        g,e=make_groups(d,lambda _:True);self.assertEqual(len(g),1);self.assertEqual(g[0]['members'],list(range(5)))
        c=FileChecks();c.set(g[0]['members'][1:],True);self.assertEqual(c.file_ids(),{1,2,3,4})
        c.set([2],False);c.set([0],True);self.assertEqual(c.file_ids(),{0,1,3,4})
    def test_chain_no_false_match(self):
        d=dict(entries=[entry(0,100),entry(1,300),entry(2,200),entry(3,400)],pairs=[edge(0,1,'Ähnliches Foto'),edge(0,2,'Ähnliches Foto'),edge(2,3,'Ähnliches Foto')])
        g,e=make_groups(d,lambda _:True);self.assertEqual(g[0]['members'],[3,1,2,0])
        self.assertIn('Indirekt',compare(3,1,e)['kind']);self.assertEqual(compare(3,2,e)['offset_a'],5)
    def test_video_duration(self):
        d=dict(entries=[entry(0,500,10),entry(1,200,30),entry(2,300,30)],pairs=[edge(0,1,'Video-Teilinhalte'),edge(1,2,'Ähnliches Video')])
        g,e=make_groups(d,lambda _:True);self.assertEqual(g[0]['members'],[2,1,0])
    def test_removed(self):
        d=dict(entries=[entry(i,10) for i in range(4)],pairs=[edge(0,1),edge(2,3)])
        g,e=make_groups(d,lambda p:p!='1');self.assertEqual([x['members'] for x in g],[[2,3]])
if __name__=='__main__':unittest.main()
