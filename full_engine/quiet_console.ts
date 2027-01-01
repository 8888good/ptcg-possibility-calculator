// stdout is exclusively the local JSON-lines protocol, including when an
// upstream card contains a debugging log. The desktop bridge discards stderr.
import { format } from 'node:util';
const log=(...args:any[])=>{process.stderr.write(format(...args)+'\n');};
console.log=log;console.info=log;console.warn=log;console.error=log;console.debug=log;
