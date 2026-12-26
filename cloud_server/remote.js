'use strict';
const $=id=>document.getElementById(id);let token='',selected='',tab='Overview',serial=0;let liveSocket=null,liveRetry=null;let lastLiveEvidenceCount=-1;
const e=(tag,text,parent,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;if(parent)parent.append(n);return n;};
const msg=(v='')=>$('message').textContent=v;
function btn(parent,label,handler,cls=''){const b=e('button',label,parent,cls);b.type='button';b.onclick=async()=>{b.disabled=true;msg();try{await handler();}catch(err){msg(err.message)}finally{b.disabled=false}};return b;}
function frm(parent,inputs,label,handler){const f=e('form',undefined,parent,'form-grid');inputs.forEach(([caption,name,type])=>{const l=e('label',caption,f),i=e('input',undefined,l);i.name=name;i.required=true;i.type=type||'text';if(type==='password')i.minLength=6;});const b=e('button',label,f);f.onsubmit=async ev=>{ev.preventDefault();b.disabled=true;msg();try{await handler(Object.fromEntries(new FormData(f)));f.reset();}catch(ex){msg(ex.message)}finally{b.disabled=false}};return f;}
function tbl(parent,heads,rows){const table=e('table',undefined,parent),tr=e('tr',undefined,e('thead',undefined,table));heads.forEach(h=>e('th',h,tr));const body=e('tbody',undefined,table);rows.forEach(row=>{const r=e('tr',undefined,body);row.forEach(c=>{const td=e('td',undefined,r);if(typeof c==='function')c(td);else td.textContent=c??'—'})});return table;}
async function request(path,method='GET',body,scoped=false){const headers={'Content-Type':'application/json',...(token?{'Authorization':'Bearer '+token}:{}),...(scoped?{'X-Hesham-Tablet-ID':selected}:{})};const r=await fetch(path,{method,headers,...(body===undefined?{}:{body:JSON.stringify(body)}),cache:'no-store'});let data;try{data=await r.json()}catch{data={detail:'Unable to complete request'}}if(!r.ok){if(r.status===401&&token)signOut(false);throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail||data))}return data;}
const fleet=(name,method='GET',data)=>request('/api/v1/fleet/'+name,method,data);
const api=(name,method='GET',data)=>request('/api/v1/remote/'+name,method,data,true);
function signOut(remote=true){stopFleetLive();stopLive();if(remote&&token)fleet('logout','POST').catch(()=>{});token='';selected='';serial++;$('login').hidden=false;$('dashboard').hidden=true;$('link-panel').hidden=true;$('fleet-view').hidden=false;$('detail-view').hidden=true;msg()}
async function authenticated(response){token=response.session_token;$('login').hidden=true;$('dashboard').hidden=false;$('identity').textContent='Fleet overview';$('breadcrumb').textContent='ALL FORKLIFTS';await showFleet();}
$('choose-login').onclick=()=>{ $('fleet-signin').hidden=false;$('fleet-register').hidden=true;$('choose-login').className='active';$('choose-register').className='';};
$('choose-register').onclick=()=>{ $('fleet-signin').hidden=true;$('fleet-register').hidden=false;$('choose-login').className='';$('choose-register').className='active';};
$('fleet-signin').onsubmit=async ev=>{ev.preventDefault();msg();const b=ev.target.querySelector('button');b.disabled=true;try{await authenticated(await fleet('login','POST',Object.fromEntries(new FormData(ev.target))));ev.target.reset()}catch(ex){msg(ex.message)}finally{b.disabled=false}};
$('fleet-register').onsubmit=async ev=>{ev.preventDefault();msg();const b=ev.target.querySelector('button');b.disabled=true;try{const d=Object.fromEntries(new FormData(ev.target));await authenticated(await fleet('register','POST',{fleet:{username:d.fleet_username,password:d.fleet_password},tablet:{tablet_id:d.tablet_id,username:d.tablet_username,password:d.tablet_password}}));ev.target.reset()}catch(ex){msg(ex.message)}finally{b.disabled=false}};
$('link-device').onclick=()=>{$('link-panel').hidden=!$('link-panel').hidden};
$('link-form').onsubmit=async ev=>{ev.preventDefault();msg();const b=ev.target.querySelector('button');b.disabled=true;try{await fleet('link','POST',{tablet:Object.fromEntries(new FormData(ev.target))});ev.target.reset();$('link-panel').hidden=true;await showFleet();msg('Forklift linked successfully.')}catch(ex){msg(ex.message)}finally{b.disabled=false}};
$('back-fleet').onclick=()=>showFleet();$('logout').onclick=()=>signOut();
const navs=['Overview','Drivers','Checklist','Checklist history','AI / DMS settings','Human detection','GPS / Speed','Contacts','Notifications','Cameras / Snapshot','Violation Evidence','Recording / Calls','Storage Policy','Events'];
let fleetSocket=null,fleetReopen=null;
function stopFleetLive(){if(fleetReopen){clearTimeout(fleetReopen);fleetReopen=null}if(fleetSocket){fleetSocket.onclose=null;fleetSocket.close();fleetSocket=null}}
function fleetLive(){
 stopFleetLive();if(!token||selected||$('fleet-view').hidden)return;
 const scheme=location.protocol==='https:'?'wss:':'ws:';
 const ws=new WebSocket(scheme+'//'+location.host+'/api/v1/fleet/live');fleetSocket=ws;
 ws.onopen=()=>ws.send(JSON.stringify({token}));
 ws.onmessage=ev=>{try{const d=JSON.parse(ev.data);if(d.type==='fleet_overview'&&!selected&&token)renderFleet(d.tablets)}catch(_){}};
 ws.onclose=()=>{if(fleetSocket===ws&&token&&!selected)fleetReopen=setTimeout(fleetLive,5000)};
 ws.onerror=()=>ws.close();
}
function renderFleet(items){
 const grid=$('fleet-grid'),stats=$('fleet-stats');grid.replaceChildren();stats.replaceChildren();
 [['Total forklifts',items.length],['Online',items.filter(x=>x.online).length],['Offline',items.filter(x=>!x.online).length],['Active drivers',items.filter(x=>x.online&&x.driver_id).length]].forEach(([label,n])=>{let card=e('div',undefined,stats,'stat');e('span',label,card);e('strong',String(n),card)});
 if(!items.length)e('p','No forklifts linked yet. Select + Add forklift to connect another tablet.',grid);
 for(const row of items){const b=btn(grid,'',()=>openTablet(row.tablet_id),'forklift');b.replaceChildren();const pill=e('span',row.license_active?(row.online?'Online':'Offline'):'License inactive',b,'pill'+(row.license_active?(row.online?'':' down'):' bad'));e('h3',row.name||'Forklift '+row.tablet_id,b);e('div','Forklift ID: '+row.tablet_id,b,'muted');for(const [k,v] of [['Driver',row.driver_id||'Unassigned'],['Speed',row.speed_kmh?row.speed_kmh+' km/h':'Not reported'],['Shift',row.shift_active?'Active':'Inactive / unknown'],['Location',row.location||'Not reported'],['Last seen',row.last_seen?new Date(row.last_seen).toLocaleString():'Never']]){const m=e('div',undefined,b,'meta');e('span',k,m);e('span',v,m)}if(row.latest_violation){const alert=e('div','LATEST VIOLATION: '+row.latest_violation.kind+' — '+(row.latest_violation.detail||'')+' · '+new Date(row.latest_violation.at).toLocaleTimeString(),b,'notice warning');alert.style.marginTop='8px';}if(!row.access_enabled)pill.textContent='Access disabled';}
}
async function showFleet(){stopLive();selected='';const seq=++serial;$('fleet-view').hidden=false;$('detail-view').hidden=true;$('back-fleet').hidden=true;$('identity').textContent='Fleet overview';$('breadcrumb').textContent='ALL FORKLIFTS';const data=await fleet('tablets');if(seq!==serial||selected||!token)return;renderFleet(data.tablets);fleetLive();
}
async function openTablet(id){stopFleetLive();selected=id;startLive();tab='Overview';$('fleet-view').hidden=true;$('detail-view').hidden=false;$('back-fleet').hidden=false;$('identity').textContent='Forklift '+id;$('breadcrumb').textContent='FLEET / '+id;let nav=$('nav');nav.replaceChildren();navs.forEach(n=>btn(nav,n,()=>showTab(n),n===tab?'active':''));await showTab('Overview')}
function updateNav(){Array.from($('nav').children).forEach(b=>b.className=b.textContent===tab?'active':'')}
async function showTab(name){tab=name;updateNav();const seq=++serial,content=e('div');msg();if($('content').dataset.tab!==name||$('content').dataset.tablet!==selected){$('content').replaceChildren(e('p','Loading '+name+'…'));$('content').dataset.tab=name;$('content').dataset.tablet=selected;}try{
 if(name==='Overview'){const [status,me]=await Promise.all([api('status'),api('me')]);const state=e('div',undefined,content,'toolbar');e('h2',status.online?'● Online forklift':'○ Offline forklift',state);e('span','Last heartbeat: '+(status.last_seen?new Date(status.last_seen).toLocaleString():'Never'),state,'muted');tbl(content,['Metric','Current value'],[['Forklift ID',selected],['Forklift name',me.name],['Working driver',status.driver_id||'Not reported'],['Shift',status.shift_id||'Not reported'],['Speed',status.speed_kmh?status.speed_kmh+' km/h':'Unavailable'],['Location',status.location||'Unavailable'],['PLC',status.plc_status||'Unavailable'],['License expiry',me.expires_at||'Unknown']]);e('p','Offline/unavailable readings are never represented as live.',content,'notice');btn(content,'Refresh',()=>showTab(name));}
 else if(name==='Drivers'){const d=await api('users');e('h2','Drivers and access',content);tbl(content,['Driver ID','Role','Assigned forklift','Status','Actions'],d.users.map(u=>[u.username,u.role,u.forklift,u.enabled?'Active':'Disabled',td=>{if(u.role==='driver'){btn(td,u.enabled?'Disable':'Enable',async()=>{await api('users/'+encodeURIComponent(u.username)+'/enabled','PUT',{enabled:!u.enabled});await showTab(name)});btn(td,'Remove access',async()=>{if(confirm('Disable driver account and revoke active sessions?')){await api('users/'+encodeURIComponent(u.username),'DELETE');await showTab(name)}},'ghost')}}]));e('h3','Add new driver',content);frm(content,[['Driver ID','username'],['Access Code (6+ chars)','password','password'],['Forklift ID','forklift']],'Add driver',async d=>{await api('users','POST',{...d,role:'driver'});await showTab(name)});}
 else if(name==='Checklist'){const d=await api('checklist');e('h2','Pre-shift checklist template',content);tbl(content,['Inspection item','Controls'],d.items.map(i=>[i.label,td=>{btn(td,'Edit',async()=>{const label=prompt('Edit checklist item',i.label);if(label&&label.trim()){await api('checklist/'+i.id,'PUT',{label:label.trim()});await showTab(name)}});btn(td,'Remove',async()=>{if(confirm('Disable checklist item? Historical submissions remain available.')){await api('checklist/'+i.id,'DELETE');await showTab(name)}},'ghost')} ]));frm(content,[['Checklist item','label']],'Add item',async d=>{await api('checklist','POST',d);await showTab(name)});e('p','Template edits must not rewrite past checklist submissions.',content,'muted')}
 else if(name==='Checklist history'){const d=await api('checklist-history');e('h2','Submitted checklist activity',content);const filter=e('label','Show date',content),date=e('input',undefined,filter);date.type='date';date.value=new Date().toLocaleDateString('en-CA');const container=e('div',undefined,content);function fill(){container.replaceChildren();tbl(container,['Time','Result','Driver / answer detail','Shift'],d.events.filter(r=>new Date(r.at).toLocaleDateString('en-CA')===date.value).map(r=>[new Date(r.at).toLocaleString(),r.kind,r.detail,r.shift_id]))}date.onchange=fill;fill();e('p','Includes only checklist events the tablet has successfully synced; the backend does not yet store full signed answer sheets.',content,'notice warning')}
 else if(['AI / DMS settings','Human detection','GPS / Speed','Contacts','Notifications','Storage Policy'].includes(name)){const [c,cap]=await Promise.all([api('config'),api('capabilities')]);e('h2',name,content);e('p','Changes are applied to your forklift when it is online. Safety controls are managed locally.',content,'notice');const fields=e('div',undefined,content,'settings'),picked=[];const subset=k=>name==='AI / DMS settings'?k.startsWith('dms.'):name==='Human detection'?k.startsWith('ai.'):name==='GPS / Speed'?(k==='speed_limit'||k.startsWith('gps.')):name==='Contacts'?k.startsWith('contacts.'):name==='Storage Policy'?k.startsWith('media_'):k.startsWith('notifications.');for(const [key,spec] of Object.entries(cap.settings).filter(([k])=>subset(k))){const label=e('label',key.replaceAll('_',' '),fields);let input;if(spec.type==='boolean'){input=e('select',undefined,label);[['','Keep unchanged'],['true','Enabled'],['false','Disabled']].forEach(([v,t])=>{let o=e('option',t,input);o.value=v})}else{input=e('input',undefined,label);input.type=['integer','number'].includes(spec.type)?'number':'text';if(input.type==='number'){input.min=spec.min;input.max=spec.max;input.step=spec.type==='integer'?'1':'any'}else input.maxLength=spec.maxLength||1000}input.value=c.settings[key]===undefined||c.settings[key]==='Saved (hidden)'?'':String(c.settings[key]);if(c.settings[key]==='Saved (hidden)')input.placeholder='Saved privately — enter to replace';picked.push({key,spec,input,old:input.value})}btn(content,'Save changes',async()=>{const settings={};for(const {key,spec,input,old} of picked){if(input.value===''||input.value===old)continue;if(!input.checkValidity())throw Error('Invalid '+key);settings[key]=spec.type==='boolean'?input.value==='true':['integer','number'].includes(spec.type)?Number(input.value):input.value}if(!Object.keys(settings).length){msg('No changes selected');return}if(confirm('Apply these settings to forklift '+selected+'?')){await api('config','PATCH',{version:c.version,settings});await showTab(name);msg('Settings saved. Your forklift must be online to receive changes.')}});}
 else if(name==='Cameras / Snapshot'){e('h2','AHD camera overview',content);e('p','Snapshots are requested on demand from the tablet AHD preview (not a continuous live stream). Images may be unavailable when the preview or network connection is offline. Full live video streaming is not implemented.',content,'notice warning');const g=e('div',undefined,content,'camera-grid');for(let i=1;i<=4;i++){const c=e('div',undefined,g,'camera');e('strong','AHD '+i,c);const preview=e('div','No recent snapshot',c,'preview'),stamp=e('p','',c,'muted');async function load(){const d=await api('snapshot/'+i);preview.replaceChildren();const im=e('img',undefined,preview);im.alt='AHD '+i+' recent captured frame';im.src='data:image/jpeg;base64,'+d.jpeg_base64;im.style='max-width:100%;max-height:210px;object-fit:contain';stamp.textContent='Captured: '+new Date(d.captured_at).toLocaleString()}btn(c,'Request fresh snapshot',async()=>{const d=await api('commands','POST',{action:'request_snapshot',camera:i});msg('Snapshot command '+d.command_id+' queued; wait for tablet sync, then select View latest.')});btn(c,'View latest snapshot',load,'ghost')}}
 else if(name==='Recording / Calls'){e('h2','Recorder and saved contact requests',content);e('p','Recording requests require the VT-7A vendor recorder integration. Call requests require local driver confirmation and telephony capability; web cannot dial through a remote SIM directly.',content,'notice warning');const r=e('div',undefined,content,'section-card');e('h3','Vendor recorder',r);btn(r,'Request recording ON',async()=>{await api('commands','POST',{action:'set_recording',enabled:true});msg('Recording request queued; confirm acknowledgement below.')});btn(r,'Request recording OFF',async()=>{await api('commands','POST',{action:'set_recording',enabled:false});msg('Stop request queued; confirm acknowledgement below.')},'ghost');const call=e('div',undefined,content,'section-card');e('h3','Call saved contact',call);const c=await api('config');for(let slot=1;slot<=5;slot++){const label=c.settings['contacts.name'+slot]||'Contact '+slot;btn(call,'Request call: '+label,async()=>{await api('commands','POST',{action:'request_call',slot});msg('Call request queued for local confirmation. No phone number displayed.')})}const log=e('div',undefined,content);async function logs(){const data=await api('commands');log.replaceChildren();tbl(log,['Request','Action','Status','Device result'],data.commands.map(x=>[x.id,x.action,x.status,x.result||'Pending']))}btn(content,'Refresh device acknowledgements',logs);await logs()}
 else if(name==='Violation Evidence'){
  e('h2','Violation Evidence',content);
  e('p','Snapshots and recordings are saved on the forklift memory card. Select a file to view it securely while the forklift is online. No permanent media copy is kept in this platform.',content,'notice');
  const actions=e('div',undefined,content,'toolbar');
  const output=e('div',undefined,content,'section-card');
  async function listing(){
    const data=await api('evidence');output.replaceChildren();
    if(!data.available){e('p','No recording list received yet. Select Refresh recordings and check that the forklift is online.',output);return}
    if(!data.items.length){e('p','No violation evidence is available on the removable memory card.',output);return}
    const ordered=[...data.items].sort((a,b)=>b.timestamp_ms-a.timestamp_ms);
    tbl(output,['Captured','Event','Camera','Media','Size','View'],ordered.map(item=>[
      new Date(item.timestamp_ms).toLocaleString(),item.event,'AHD '+item.camera,item.kind,
      Math.round(item.size/1024)+' KB',cell=>btn(cell,item.kind==='snapshot'?'View image':'Play video',()=>watch(item))
    ]));
  }
  async function watch(item){
    msg('Retrieving selected evidence from forklift...');
    const r=await api('commands','POST',{action:'deliver_evidence',media_id:item.id,kind:item.kind});
    const box=e('div',undefined,content,'section-card');e('h3','Evidence '+item.event,box);
    const state=e('p','Waiting for forklift to prepare file...',box);
    for(let attempt=0;attempt<240;attempt++){
      if(!token||selected===''||tab!=='Violation Evidence')return;
      await new Promise(resolve=>setTimeout(resolve,2000));
      const st=await api('evidence/'+item.id+'/status');
      state.textContent=st.state==='transferring'?'Receiving '+Math.round((st.received||0)/1024)+' KB / '+Math.round((st.size||0)/1024)+' KB':st.state==='waiting'?'Waiting for forklift connection...':'Ready';
      if(st.state!=='ready')continue;
      const playback=await api('evidence/'+item.id+'/view-ticket','POST',{kind:item.kind});
      const url=playback.url;
      if(item.kind==='snapshot'){
        const im=e('img',undefined,box);im.src=url;im.alt='Violation snapshot';
        im.referrerPolicy='no-referrer';im.style='max-width:100%;max-height:500px;object-fit:contain';
      }else{
        const vid=e('video',undefined,box);vid.src=url;vid.controls=true;vid.playsInline=true;
        vid.preload='metadata';vid.style='max-width:100%;max-height:500px';vid.autoplay=false;
      }
      state.textContent='Ready to view. Original remains on the forklift memory card.';
      msg('Evidence ready');return;
    }
    state.textContent='Request timed out. Check forklift connectivity and retry.';
  }
  btn(actions,'Refresh recordings',async()=>{await api('commands','POST',{action:'refresh_evidence'});msg('Update requested. Reopen this section after forklift synchronization.')});
  btn(actions,'View available recordings',listing);await listing();
 }
 else if(name==='Events'){const data=await api('events?limit=200');e('h2','Detection & audit events',content);tbl(content,['Time','Event','Detail','Shift'],data.events.map(x=>[new Date(x.at).toLocaleString(),x.kind,x.detail,x.shift_id]));btn(content,'Refresh',()=>showTab(name))}
 if(seq===serial&&selected)$('content').replaceChildren(content);
 }catch(err){if(seq===serial)msg(err.message)}}
let refreshBusy=false;setInterval(async()=>{if(refreshBusy||!token||document.hidden)return;refreshBusy=true;try{if(selected&&tab==='Overview')await showTab(tab);else if(!selected)await showFleet();}catch(err){msg(err.message)}finally{refreshBusy=false}},20000);

// V4: websocket status synchronization (tokens are not exposed in URLs).
function stopLive(){
  if(liveRetry){clearTimeout(liveRetry);liveRetry=null;}
  if(liveSocket){const ws=liveSocket;liveSocket=null;ws.onclose=null;ws.close();}
}
function startLive(){
  stopLive();lastLiveEvidenceCount=-1;
  if(!token||!selected)return;
  const tablet=selected;
  const scheme=location.protocol==='https:'?'wss:':'ws:';
  const socket=new WebSocket(scheme+'//'+location.host+'/api/v1/remote/live');
  liveSocket=socket;
  socket.onopen=()=>socket.send(JSON.stringify({token,tablet_id:tablet}));
  socket.onmessage=ev=>{
    if(socket!==liveSocket||selected!==tablet)return;
    let d;try{d=JSON.parse(ev.data)}catch{return}
    if(d.type!=='fleet_status')return;
    const state=d.status||{};
    $('identity').textContent='Forklift '+tablet+' · '+(state.online?'Online':'Offline');
    // Refresh evidence list when the tablet finishes saving an event clip.
    // Never disrupt an open MP4 player or snapshot view while the admin is viewing it.
    if(typeof d.evidence_count==='number' && d.evidence_count!==lastLiveEvidenceCount){
      const hadCount=lastLiveEvidenceCount>=0;
      lastLiveEvidenceCount=d.evidence_count;
      if(hadCount && tab==='Violation Evidence' && !document.querySelector('#content video') && !document.querySelector('#content img')){
        showTab('Violation Evidence').catch(err=>msg(err.message));
      }
    }
    // Do not re-render media controls during playback.
    if(tab==='Overview' && state.last_seen && !document.hidden){
      // Existing polling is retained as a fallback.
    }
  };
  socket.onclose=()=>{
    if(socket!==liveSocket)return;
    liveSocket=null;
    if(token && selected===tablet)liveRetry=setTimeout(startLive,4000);
  };
}
