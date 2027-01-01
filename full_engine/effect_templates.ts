/** Shared declarative families. Bindings supply values; no text/code evaluation. */
import definitions from '../config/effect_template_families.json';
function validate(value:any,spec:any,name:string){
  let valid=false;
  switch(spec.type){
    case 'integer':valid=Number.isSafeInteger(value)&&value>=(spec.minimum??0)&&value<=(spec.maximum??60);break;
    case 'boolean':valid=typeof value==='boolean';break;
    case 'string':valid=typeof value==='string'&&value.length<=(spec.max_length??128);break;
    case 'enum':valid=spec.values.includes(value);break;
    case 'array':valid=Array.isArray(value)&&value.length<=(spec.max_items??60);if(valid)value.forEach((v:any)=>validate(v,spec.items,name+'[]'));break;
    case 'object':valid=value!==null&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).every(k=>k in spec.properties)&&(spec.required||[]).every((k:string)=>k in value);
      if(valid)for(const k of Object.keys(value))validate(value[k],spec.properties[k],name+'.'+k);break;
  }
  if(!valid)throw Error('Invalid effect parameter: '+name);
}
function parameters(specs:any,values:any={}){
  if(!values||typeof values!=='object'||Array.isArray(values)||Object.keys(values).some(k=>!(k in specs)))throw Error('Undefined effect parameter');
  const result:any={};for(const [name,spec] of Object.entries(specs) as any){
    if(!(name in values)&&!('default' in spec))throw Error('Missing effect parameter: '+name);
    result[name]=structuredClone(name in values?values[name]:spec.default);validate(result[name],spec,name);
  }return result;
}
function substitute(value:any,params:any):any{
  if(Array.isArray(value))return value.map(v=>substitute(v,params));
  if(value!==null&&typeof value==='object'){
    if('$param' in value){if(Object.keys(value).length!==1||!(value.$param in params))throw Error('Undefined parameter reference');return structuredClone(params[value.$param]);}
    if('$select' in value){const c=value.$select,key=params[c.parameter];if(!(key in c.cases))throw Error('No parameter branch');return substitute(c.cases[key],params);}
    if(Object.keys(value).some(k=>k.startsWith('$')))throw Error('Unknown template operation');
    return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,substitute(v,params)]));
  }return value;
}
export function instantiateTemplate(binding:any,library:any=definitions):any{
  const template=library.templates[binding.template];if(!template)throw Error('Unknown effect family: '+binding.template);
  const p=parameters(template.parameters,binding.parameters),usage=parameters(library.usage_parameters,binding.usage);
  const scope=binding.scope||'trainer';if(!['trainer','ability','attack'].includes(scope))throw Error('Unknown effect scope');
  return {...substitute(template.program,p),...usage,scope};
}
