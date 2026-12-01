import {useEffect, useState} from 'react';

export async function api(path:string, body?:object) {
  const response = await fetch('/api/'+path, body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {});
  const data = await response.json().catch(()=>({detail:'Start the local API to continue.'}));
  if (!response.ok || data.detail) throw new Error(typeof data.detail==='string' ? data.detail : 'Check the configuration fields.');
  return data;
}

export default function Config() {
  const [values,setValues]=useState({endpoint:'',model:'',agent_model:'',agent_name:'Skill editor',agent_instructions:'',api_key:''});
  const [hasKey,setHasKey]=useState(false),[ready,setReady]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
  async function load(){
    try {const {key_configured,...data}=await api('settings'); setValues({...data,api_key:''});setHasKey(key_configured);setReady(true);setMessage('');}
    catch(e){setMessage(String(e));}
  }
  useEffect(()=>{void load()},[]);
  async function submit(test:boolean){
    setBusy(true);
    try {await api(test?'settings/test':'settings',values);if(!test) await load();setMessage(test?'Connection successful.':'Configuration saved.');}
    catch(e){setMessage(String(e));}finally{setBusy(false);}
  }
  const field=(key:keyof typeof values,label:string,note:string)=> <label>{label}<small className="fieldnote">{note}</small><input type={key==='api_key'?'password':'text'} value={values[key]} onChange={e=>setValues({...values,[key]:e.target.value})}/></label>;
  return <section className="content"><div className="pagehead"><h1>Config</h1><p>Choose the gateway and agent that revise your skills.</p></div><form className="settingscard" onSubmit={e=>{e.preventDefault();void submit(false)}}>
    <h2>LLM connection</h2><div className="fields">{field('endpoint','API endpoint','OpenAI-compatible base URL, typically ending in /v1.')}{field('model','Default model','Exact model identifier accepted by the gateway.')}{field('api_key','API key',hasKey?'A key is saved. Leave blank to keep it for this endpoint.':'Stored by the local backend.')}</div>
    <h2>Revision agent</h2><div className="fields">{field('agent_name','Agent name','Name shown with each proposed revision.')}{field('agent_model','Agent or model ID override','Optional. Use the gateway’s agent ID if exposed as a model, or leave blank for the default model.')}<label>Agent instructions<textarea required rows={5} value={values.agent_instructions} onChange={e=>setValues({...values,agent_instructions:e.target.value})}/></label></div>
    <div className="settingsactions"><button type="button" className="secondary" disabled={!ready||busy} onClick={()=>submit(true)}>Test connection</button><button className="primary" disabled={!ready||busy}>Save configuration</button></div><p role="status">{message}</p>{!ready&&message&&<button type="button" onClick={load}>Reload configuration</button>}</form></section>;
}
