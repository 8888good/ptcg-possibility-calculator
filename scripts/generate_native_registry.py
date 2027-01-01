"""Discover new card classes without relying on hand-maintained set indexes."""
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]

def main():
    base=ROOT/'full_engine';vendor=base/'vendor/twinleaf/sets';files=[]
    for era in ('10-scarlet-and-violet','11-mega-evolution'):
        for path in sorted((vendor/era).rglob('*.ts')):
            if path.name=='index.ts' or any(x in path.parts for x in ('tests','test')) or '.spec.' in path.name or '.test.' in path.name:continue
            files.append(path)
    lines=["import { Card } from './vendor/twinleaf/game/store/card/card';"]
    for i,path in enumerate(files):lines.append(f'import * as M{i} from "./{path.relative_to(base).as_posix()[:-3]}";')
    lines.append('const modules=['+','.join(f'M{i}' for i in range(len(files)))+'];')
    lines.append('const paths='+json.dumps([p.relative_to(base).as_posix() for p in files],ensure_ascii=False)+';')
    lines.append('''export const discoveryIssues:any[]=[];
export function discoverAdditionalModels(existing:any[][]){
  const seen=new Set(existing.flat().map(c=>c.constructor));const result:any[]=[];
  modules.forEach((module,index)=>{
    for(const [name,value] of Object.entries(module)){
      const Model:any=value;
      if(typeof Model!=='function'||!Model.prototype||!(Model.prototype instanceof Card)||seen.has(Model))continue;
      seen.add(Model);
      if(Model.length>0){discoveryIssues.push({path:paths[index],name,reason:'constructor_requires_arguments'});continue;}
      try{
        const card=new Model();
        if(typeof card.fullName!=='string'||typeof card.name!=='string'||!card.fullName||!card.name){
          discoveryIssues.push({path:paths[index],name,reason:'missing_printing_identity'});continue;
        }
        result.push(card);
      }catch(error:any){discoveryIssues.push({path:paths[index],name,reason:error?.message||String(error)});}
    }
  });return result;
}
''')
    content='\n'.join(lines)+'\n';out=base/'models.generated.ts'
    if not out.exists() or out.read_text(encoding='utf-8')!=content:out.write_text(content,encoding='utf-8')
    print('Discovered card implementation modules:',len(files))

if __name__=='__main__':main()
