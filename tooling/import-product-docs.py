from pathlib import Path
import re,json,hashlib,shutil,urllib.parse,sys
src=Path(sys.argv[1]).resolve();out=Path(__file__).resolve().parents[1];base=src/'docs/product'
pages=sorted([*base.glob('en/**/*.md'),*base.glob('zh-CN/**/*.md')]);page_set=set(p.resolve() for p in pages);resources=set();manifest=[]
def url(value,p):
 if re.match(r'^(?:[a-z]+:|#|//)',value):return value
 path,sep,frag=value.partition('#');target=(p.parent/urllib.parse.unquote(path)).resolve()
 if target in page_set:return '/'+target.relative_to(base).with_suffix('').as_posix()+(sep+frag if sep else '')
 if not target.exists() or not target.is_relative_to(src):raise ValueError((p,value))
 rel=target.relative_to(src)
 if '.local' in rel.parts:raise ValueError('Private reference')
 if target.is_dir():return 'https://github.com/NexusFox88/Hexagon/tree/main/'+rel.as_posix()+(sep+frag if sep else '')
 resources.add(target)
 return 'https://github.com/NexusFox88/hexagon-docs/blob/main/resources/'+rel.as_posix()+(sep+frag if sep else '')
def convert(s,p):
 # Preserve code literally; make links absolute and escape MDX text expressions.
 chunks=re.split(r'(^```[^\n]*\n[\s\S]*?^```[^\n]*$)',s,flags=re.M)
 for i in range(0,len(chunks),2):
  t=chunks[i];t=re.sub(r'<!--([\s\S]*?)-->',lambda m:'',t)
  t=re.sub(r'(!?\[[^\]\n]*\]\()([^\s)]+)(\))',lambda m:m[1]+url(m[2],p)+m[3],t)
  t=re.sub(r'(href|src)="([^"]+)"',lambda m:m[1]+'="'+url(m[2],p)+'"',t)
  parts=re.split(r'(`+[^`\n]*`+|<a\s[^>]*>|</a>)',t)
  for j in range(0,len(parts),2):parts[j]=parts[j].replace('{','&#123;').replace('}','&#125;').replace('<','&lt;')
  chunks[i]=''.join(parts)
 return ''.join(chunks)
for p in pages:
 s=p.read_text();title=s.splitlines()[0].removeprefix('# ');body=s.partition('\n')[2].lstrip();dest=p.relative_to(base).with_suffix('.mdx');q=out/dest;q.parent.mkdir(parents=True,exist_ok=True);q.write_text('---\ntitle: '+json.dumps(title,ensure_ascii=False)+'\n---\n\n'+convert(body,p))
 manifest.append({'source':p.relative_to(src).as_posix(),'destination':dest.as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'status':'converted'})
# docs.json is maintained in this repository; imports preserve navigation and redirects.
for p in resources:
 q=out/'resources'/p.relative_to(src);q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,q)
for mode in ['light','dark']:shutil.copyfile(src/f'brand-assets/hexagon-horizontal-{mode}.svg',out/f'logo/{mode}.svg')
shutil.copyfile(src/'brand-assets/hexagon-icon-light.svg',out/'favicon.svg')
(out/'migration-manifest.json').write_text(json.dumps({'source_repository':'https://github.com/NexusFox88/Hexagon','source_scope':'Current local product documentation snapshot; no private journals.','pages':manifest,'resources':[p.relative_to(src).as_posix() for p in sorted(resources)]},ensure_ascii=False,indent=2)+'\n')
(out/'.mintignore').write_text('resources/\ntooling/\nmigration-manifest.json\nAGENTS.md\nREADME.md\nblog/\nPUBLISHING.md\n')
for name in ['index.mdx','quickstart.mdx']:(out/name).unlink(missing_ok=True)
print(json.dumps({'pages':len(pages),'resources':len(resources),'navigation':'preserved'}))
