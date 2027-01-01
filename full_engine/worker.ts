import './quiet_console';
import * as readline from 'node:readline';
import { catalog } from './catalog';
import { DuelSession } from './session';
let session:DuelSession|undefined;
const lines=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
lines.on('line',(line)=>{
  let request:any;
  try{
    if(line.length>16*1024*1024)throw Error('要求過大。');
    request=JSON.parse(line);let result:any;
    switch(request.op){
      case 'catalog':result=catalog;break;
      case 'create':session=new DuelSession(request.decks,request.seed,request.names);result=session.view(request.seat??0);break;
      case 'load':session=DuelSession.load(request.data);result=session.view(request.seat??0);break;
      case 'view':if(!session)throw Error('尚未建立對戰。');result=session.view(request.seat??0);break;
      case 'act':if(!session)throw Error('尚未建立對戰。');session.act(request.command);result=session.view(request.seat??request.command.seat);break;
      case 'export':if(!session)throw Error('尚未建立對戰。');result=session.export();break;
      default:throw Error('未知的要求。');
    }
    process.stdout.write(JSON.stringify({id:request.id,ok:true,result})+'\n');
  }catch(error:any){process.stdout.write(JSON.stringify({id:request?.id,ok:false,error:error?.message||String(error)})+'\n');}
});
