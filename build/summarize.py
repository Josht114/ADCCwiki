import re,json,sys
for y in sys.argv[1:]:
  s=open(f'../site/adcc-{y}.html',encoding='utf-8').read()
  D=json.loads(re.search(r'const D=(\[.*?\]);\nconst esc',s,re.S).group(1).replace('<\\/','</'))
  for d in D:
    g=sum(1 for r in d['r'] for m in r if 'Not on record' in m)
    n=sum(1 for r in d['r'] for m in r if 'Not on record' not in m)
    print(y,d['id'],'|'.join(d.get('pod') or []),'R',len(d['r']),'m',n,'gap',g,'x',d.get('x',[]),('F' if d.get('f') else '-')+('B' if d.get('b') else '-'))
