import {useEffect, useState} from 'react';
import {api} from './Config';

const blank = {
  type: 'Skill', name: '', tagline: '', description: '', team: '', version: '1.0.0',
  instructions: '', tags: [] as string[], screenshots: [] as {url:string; caption:string}[],
  examples: [] as {title:string; input:string; result:string; status:string}[], frontmatter: {}
};
type Listing = typeof blank & {status?:string; revision?:number};
type Product = {id:string; working:Listing|null; live?:Listing; history?:{action:string; comment:string; version:string}[]};
type Role = 'contributor' | 'reviewer';

export default function Publishing({initialType, preview, refresh}:{
  initialType:string; preview:(data:any)=>void; refresh:()=>void;
}) {
  const [role,setRole]=useState<Role>('contributor');
  const [token,setToken]=useState('');
  const [products,setProducts]=useState<Product[]>([]);
  const [current,setCurrent]=useState<Product|null>(null);
  const [listing,setListing]=useState<Listing>({...blank,type:initialType});
  const [editing,setEditing]=useState(Boolean(initialType));
  const [message,setMessage]=useState('');
  const [feedback,setFeedback]=useState('');
  const [request,setRequest]=useState('');
  const [proposal,setProposal]=useState<{proposal:string;agent:string}|null>(null);
  const [busy,setBusy]=useState(false);
  const [dirty,setDirty]=useState(false);
  const frozen=role==='reviewer'||listing.status==='In review';

  async function send(path:string, key:string, body?:object) {
    const response=await fetch('/api/catalog/'+path,{
      method:body?'POST':'GET',
      headers:{'X-Demo-Token':key,...(body?{'Content-Type':'application/json'}:{})},
      body:body?JSON.stringify(body):undefined
    });
    if (!response.ok) {
      const error=await response.json().catch(()=>({}));
      throw new Error(typeof error.detail==='string'?error.detail:'Check the product fields and try again.');
    }
    return path.endsWith('/download')?response.blob():response.json();
  }

  async function run(work:()=>Promise<void>) {
    setBusy(true);
    setMessage('');
    try { await work(); }
    catch (error) {setMessage(error instanceof Error?error.message:String(error));}
    finally {setBusy(false);}
  }

  async function connect(account:Role) {
    const {token:key}=await api('catalog/session/'+account,{});
    const rows=await send('workspace',key);
    setToken(key);
    setRole(account);
    setProducts(rows);
  }
  useEffect(()=>{void run(()=>connect('contributor'));},[]);

  function open(product:Product|null,type='Skill') {
    setCurrent(product);
    setListing(product?.working??{...blank,type});
    setEditing(true);
    setFeedback('');
    setRequest('');
    setProposal(null);
    setDirty(false);
  }

  function field<K extends keyof Listing>(key:K,value:Listing[K]) {
    setListing(previous=>({...previous,[key]:value}));
    setDirty(true);
  }

  async function action(name:string, product=current) {
    await run(async()=>{
      const saved:Product=product
        ? await send('product/'+product.id,token,{action:name,revision:product.working?.revision??0,listing,comment:feedback})
        : await send('draft',token,listing);
      if (saved.working && saved.working.status!=='Changes requested') open(saved);
      else setEditing(false);
      if (name==='publish') refresh();
      setProducts(await send('workspace',token));
      setMessage(name==='publish'?'Published to the marketplace.':name==='submit'?'Submitted for review.':name==='request-changes'?'Feedback sent.':'Changes saved.');
    });
  }

  function previewProduct() {
    preview({...listing,id:current?.id??'draft-preview',preview:true,shots:[],updated:'Preview'});
  }

  async function download() {
    if (!current) return;
    await run(async()=>{
      const blob=await send('draft/'+current.id+'/download',token);
      const url=URL.createObjectURL(blob);
      const link=document.createElement('a');
      link.href=url;
      link.download=listing.type==='Skill'?'SKILL.md':current.id+'.md';
      link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
  }

  return <div className="content publishing">
    <div className="pagehead">
      <span className="eyebrow green">STUDIO</span>
      <h1>{editing?(current?listing.name||'Edit product':'Add a product'):role==='reviewer'?'Review queue':'My products'}</h1>
      <p>Prepare skills and agents for the marketplace.</p>
    </div>
    <div className="publishing-actions">
      <label>Demo account <select value={role} disabled={busy} onChange={event=>{
        const account=event.target.value as Role;
        if (dirty&&!confirm('Leave this editor and discard unsaved changes?')) return;
        void run(async()=>{await connect(account);setEditing(false);setDirty(false);});
      }}><option value="contributor">Contributor</option><option value="reviewer">Reviewer</option></select></label>
      {editing?<button className="secondary" onClick={()=>{if(!dirty||confirm('Discard unsaved changes?')) {setEditing(false);setDirty(false);}}}>{role==='reviewer'?'Back to review queue':'Back to my products'}</button>
        :role==='contributor'&&<button className="primary" onClick={()=>open(null)}>Add a product</button>}
    </div>
    {message&&<p role="status">{message}</p>}
    {!editing?<div className="panel studioform">
      {!products.length&&<p>{role==='reviewer'?'There are no releases waiting for review.':'Your saved drafts and published products will appear here.'}</p>}
      {products.map(product=><div className="publishing-row" key={product.id}>
        <div><b>{(product.working??product.live)?.name}</b><p>{product.working?.status??'Published'} {product.live&&product.working&&' · '+product.live.version+' is live'}</p></div>
        {product.working?<button className="secondary" onClick={()=>open(product)}>{role==='reviewer'?'Review':'Open'}</button>:
          <button className="secondary" disabled={busy} onClick={()=>void action('new-version',product)}>Start new version</button>}
      </div>)}
    </div>:<>
      {current?.history?.filter(item=>item.comment).map((item,i)=><p key={i}><b>Reviewer feedback · {item.version}</b> {item.comment}</p>)}
      <div className="studio-grid">
        <section className="panel studioform">
          <h2>Instructions</h2>
          <fieldset disabled={busy||frozen}>
            <label>Product type<select value={listing.type} disabled={!!current} onChange={e=>field('type',e.target.value)}><option>Skill</option><option>Agent</option></select></label>
            <label>Import Markdown<input type="file" accept=".md,.markdown,text/markdown" onChange={e=>{
              const file=e.target.files?.[0];e.target.value='';
              if(file) void run(async()=>{
                const result=await send('import',token,{content:await file.text()});
                const {ignored,...imported}=result;
                setListing(previous=>({...previous,...imported,name:imported.name||previous.name||file.name.replace(/\.[^.]+$/,'')}));
                setDirty(true);setProposal(null);
                setMessage(ignored.length?'Imported. Unsupported fields skipped: '+ignored.join(', '):'Markdown imported.');
              });
            }}/></label>
            <label>Instructions<textarea rows={10} value={listing.instructions} onChange={e=>{field('instructions',e.target.value);setProposal(null);}}/></label>
            <label>Requested change<textarea rows={2} value={request} onChange={e=>{setRequest(e.target.value);setProposal(null);}}/></label>
            <button className="secondary" disabled={!request.trim()||!listing.instructions.trim()} onClick={()=>void run(async()=>{
              setProposal(await api('studio/revise',{draft:listing.instructions,request}));
            })}>Revise with local AI</button>
            {proposal&&<div><h3>Proposed by {proposal.agent}</h3><pre>{proposal.proposal}</pre>
              <button className="secondary" onClick={()=>{field('instructions',proposal.proposal);setProposal(null);}}>Apply revision</button>
              <button className="secondary" onClick={()=>setProposal(null)}>Discard</button>
            </div>}
          </fieldset>
        </section>
        <section className="panel studioform">
          <h2>Store listing</h2>
          <fieldset disabled={busy||frozen}>
            {([['name','Product name'],['tagline','One-line summary'],['team','Owner team'],['version','Version']] as const).map(([key,label])=><label key={key}>{label}<input value={listing[key]} onChange={e=>field(key,e.target.value)}/></label>)}
            <label>Description<textarea value={listing.description} onChange={e=>field('description',e.target.value)}/></label>
            <label>Tags (comma separated)<input value={listing.tags.join(',')} onChange={e=>field('tags',e.target.value.split(','))}/></label>
            <label>Screenshots<input type="file" accept="image/png,image/jpeg,image/webp" disabled={listing.screenshots.length>=6} onChange={e=>{
              const file=e.target.files?.[0];e.target.value='';
              if (!file) return;
              if(file.size>2_000_000||!['image/png','image/jpeg','image/webp'].includes(file.type)){setMessage('Use PNG, JPEG or WebP screenshots up to 2 MB.');return;}
              void run(async()=>{
                const url=await new Promise<string>((resolve,reject)=>{
                  const reader=new FileReader();
                  reader.onload=()=>resolve(String(reader.result));
                  reader.onerror=()=>reject(new Error('Could not read the screenshot.'));
                  reader.readAsDataURL(file);
                });
                field('screenshots',[...listing.screenshots,{url,caption:''}]);
              });
            }}/></label>
            {listing.screenshots.map((shot,i)=><div className="publishing-shot" key={i}>
              <img src={shot.url} alt={shot.caption||'Uploaded screenshot'}/>
              <label>Caption<input value={shot.caption} onChange={e=>field('screenshots',listing.screenshots.map((s,index)=>index===i?{...s,caption:e.target.value}:s))}/></label>
              <button className="secondary" disabled={i===0} onClick={()=>{
                const shots=[...listing.screenshots];[shots[i-1],shots[i]]=[shots[i],shots[i-1]];field('screenshots',shots);
              }}>Move up</button>
              <button className="secondary" onClick={()=>field('screenshots',listing.screenshots.filter((_,index)=>index!==i))}>Remove</button>
            </div>)}
            {listing.examples.map((example,i)=><div key={i}>
              {([['title','Example name'],['input','Sample input'],['result','Expected output']] as const).map(([key,label])=><label key={key}>{label}<textarea value={example[key]} onChange={e=>field('examples',listing.examples.map((entry,index)=>i===index?{...entry,[key]:e.target.value}:entry))}/></label>)}
              <button className="secondary" onClick={()=>field('examples',listing.examples.filter((_,index)=>index!==i))}>Remove example</button></div>)}
            <button className="secondary" disabled={listing.examples.length>=5} onClick={()=>field('examples',[...listing.examples,{title:'',input:'',result:'',status:'Sample output'}])}>Add example</button>
          </fieldset>
        </section>
      </div>
      <div className="publishing-actions">
        <button className="secondary" onClick={previewProduct}>Preview listing</button>
        {current&&<button className="secondary" disabled={busy||dirty} onClick={()=>void download()}>Download saved package</button>}
        {!frozen&&<>
          <button className="secondary" disabled={busy||!token||!listing.name.trim()} onClick={()=>void action('save')}>Save draft</button>
          <button className="primary" disabled={busy||!current} onClick={()=>void action('submit')}>Submit for review</button>
        </>}
        {role==='contributor'&&listing.status==='In review'&&<button className="secondary" disabled={busy} onClick={()=>void action('withdraw')}>Withdraw to edit</button>}
        {role==='reviewer'&&<>
          <label>Feedback<textarea value={feedback} onChange={e=>setFeedback(e.target.value)}/></label>
          <button className="secondary" disabled={busy||!feedback.trim()} onClick={()=>void action('request-changes')}>Request changes</button>
          <button className="primary" disabled={busy} onClick={()=>void action('publish')}>Approve and publish</button>
        </>}
      </div>
    </>}
  </div>;
}
