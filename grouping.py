"""Unique file groups from the actual match graph. No inferred pair matches."""
from collections import defaultdict
import os

def priority(e,i):
    return (e.get('duration',0) if e['kind']=='Video' else 0,e.get('w',0)*e.get('h',0),e['size'],-i)

def make_groups(data, exists=os.path.exists):
    if not data:return [],{}
    entries=data['entries']
    live={i for i,e in enumerate(entries) if exists(e['path'])}
    adj=defaultdict(set); edges={}
    for p in data['pairs']:
        a,b=p['a'],p['b']
        if a==b or a not in live or b not in live or entries[a]['kind']!=entries[b]['kind']:continue
        key=tuple(sorted((a,b)))
        old=edges.get(key)
        if old is None or p['kind']=='Exakt':edges[key]=p
        adj[a].add(b);adj[b].add(a)
    groups=[];seen=set()
    for i in sorted(adj):
        if i in seen:continue
        stack=[i];seen.add(i);members=[]
        while stack:
            a=stack.pop();members.append(a)
            for b in adj[a]:
                if b not in seen:seen.add(b);stack.append(b)
        members.sort(key=lambda i:priority(entries[i],i),reverse=True)
        kinds={edges[tuple(sorted((a,b)))]['kind'] for a in members for b in adj[a] if a<b}
        groups.append(dict(members=members,kinds=kinds))
    groups.sort(key=lambda g:(-entries[g['members'][0]].get('w',0)*entries[g['members'][0]].get('h',0),g['members'][0]))
    return groups,edges

def compare(a,b,edges):
    p=edges.get(tuple(sorted((a,b))))
    if p is None:
        return dict(a=a,b=b,kind='Indirekt – kein direkter Treffer zu A',score=None,offset_a=0,offset_b=0,span=0)
    q=dict(p)
    if p['a']!=a:q['offset_a'],q['offset_b']=p['offset_b'],p['offset_a']
    q.update(a=a,b=b)
    return q

class FileChecks:
    def __init__(self):self.cells=set()
    def clear(self):self.cells.clear()
    def file_ids(self):return set(self.cells)
    def hidden_ids(self,rows):return self.cells-{int(r) for r in rows}
    def remove_files(self,ids):self.cells.difference_update(ids)
    def set(self,ids,on):
        if on:self.cells.update(ids)
        else:self.cells.difference_update(ids)
