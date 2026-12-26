'use strict';
// Four-camera WebRTC viewer. Uses the helpers declared in remote.js.
const liveView=(()=>{
 let pc=null,sessionId='',run=0,timer=null,owner='';
 const base='/api/v1/remote/webrtc';
 const sleep=ms=>new Promise(r=>setTimeout(r,ms));
 function headers(){return{'Content-Type':'application/json','Authorization':'Bearer '+token,'X-Hesham-Tablet-ID':owner}}
 function stop(){
  run++;if(timer){clearTimeout(timer);timer=null}
  // Credentials are captured here: stop() also runs while signing out or switching forklift.
  if(sessionId&&token)fetch(base+'/sessions/'+sessionId,{method:'DELETE',headers:headers(),keepalive:true}).catch(()=>{});
  sessionId='';
  if(pc){pc.getReceivers().forEach(r=>r.track&&r.track.stop());pc.close();pc=null}
  document.querySelectorAll('.live-tile video').forEach(v=>{v.srcObject=null});
 }
 function gathered(peer){
  if(peer.iceGatheringState==='complete')return Promise.resolve();
  return new Promise(resolve=>{const done=()=>{clearTimeout(limit);peer.removeEventListener('icegatheringstatechange',check);resolve()};const check=()=>{if(peer.iceGatheringState==='complete')done()};const limit=setTimeout(done,4000);peer.addEventListener('icegatheringstatechange',check)});
 }
 function render(content){
  stop();
  const call=(path,method,data)=>api('webrtc/'+path,method,data);
  e('h2','Live video — 4 cameras',content);
  e('p','Video goes from the tablet to this browser over WebRTC and is not recorded or stored by the server. The tablet camera screen must be open and the tablet online.',content,'notice');
  const bar=e('div',undefined,content,'toolbar');
  const picks=e('div',undefined,bar,'live-picks');
  const boxes=[1,2,3,4].map(n=>{const l=e('label',undefined,picks),i=e('input',undefined,l);i.type='checkbox';i.checked=true;l.append(' AHD '+n);return i});
  const qualityLabel=e('label','Quality',bar),quality=e('select',undefined,qualityLabel);
  [['low','Low (saves data)'],['medium','Medium'],['high','High']].forEach(([v,t])=>{const o=e('option',t,quality);o.value=v});quality.value='medium';
  const actions=e('div',undefined,bar,'actions');
  const state=e('p','Stopped',content,'muted');
  const grid=e('div',undefined,content,'live-grid');
  const tiles=[1,2,3,4].map(n=>{
   const tile=e('div',undefined,grid,'live-tile'),head=e('div',undefined,tile,'live-head');e('strong','AHD '+n,head);
   const video=e('video',undefined,tile);video.muted=true;video.autoplay=true;video.playsInline=true;
   btn(head,'Solo',async()=>{const solo=tile.classList.toggle('solo');grid.classList.toggle('has-solo',solo);tiles.forEach(t=>{if(t.tile!==tile)t.tile.classList.remove('solo')})},'ghost');
   btn(head,'Full screen',async()=>{if(video.requestFullscreen)await video.requestFullscreen();else if(video.webkitEnterFullscreen)video.webkitEnterFullscreen();else throw Error('Full screen is not supported by this browser')},'ghost');
   btn(head,'Save frame',async()=>{
    if(!video.videoWidth)throw Error('No live frame from AHD '+n+' yet');
    const canvas=document.createElement('canvas');canvas.width=video.videoWidth;canvas.height=video.videoHeight;canvas.getContext('2d').drawImage(video,0,0);
    const a=document.createElement('a');a.href=canvas.toDataURL('image/jpeg',0.92);a.download='forklift '+selected+' AHD'+n+' '+new Date().toISOString().replaceAll(':','-')+'.jpg';a.click();
   },'ghost');
   return{tile,video};
  });
  const chosen=()=>boxes.map((b,i)=>b.checked?i+1:0).filter(Boolean);
  async function change(){
   if(!chosen().length){boxes[0].checked=true}
   tiles.forEach((t,i)=>t.tile.classList.toggle('off',!boxes[i].checked));
   if(sessionId)try{await call('sessions/'+sessionId,'PATCH',{cameras:chosen(),quality:quality.value})}catch(ex){msg(ex.message)}
  }
  boxes.forEach(b=>b.onchange=change);quality.onchange=change;
  async function start(){
   stop();const mine=run;owner=selected;
   if(!window.RTCPeerConnection)throw Error('This browser does not support WebRTC');
   state.textContent='Preparing connection…';
   const config=await call('config');if(mine!==run)return;
   const peer=new RTCPeerConnection({iceServers:config.ice_servers});pc=peer;
   const slots=tiles.map(()=>peer.addTransceiver('video',{direction:'recvonly'}));
   peer.ontrack=ev=>{const i=slots.indexOf(ev.transceiver);if(i<0)return;tiles[i].video.srcObject=new MediaStream([ev.track]);tiles[i].video.play().catch(()=>{})};
   peer.onconnectionstatechange=()=>{
    if(pc!==peer)return;const s=peer.connectionState;
    if(s==='connected')state.textContent='Live';
    else if(s==='disconnected')state.textContent='Connection interrupted — waiting to recover…';
    else if(s==='failed'){stop();state.textContent=config.turn_configured?'Connection failed. Check the network and press Start again.':'Connection failed. These two networks probably need a TURN server, which is not configured.'}
   };
   await peer.setLocalDescription(await peer.createOffer());await gathered(peer);if(mine!==run)return;
   const created=await call('sessions','POST',{sdp:peer.localDescription.sdp,cameras:chosen(),quality:quality.value});
   if(mine!==run){fetch(base+'/sessions/'+created.session_id,{method:'DELETE',headers:headers()}).catch(()=>{});return}
   sessionId=created.session_id;state.textContent='Waiting for the forklift tablet…';
   let answered=false,errors=0;const deadline=Date.now()+30000;
   const poll=async()=>{
    if(mine!==run)return;
    if(!grid.isConnected&&answered){stop();return}
    try{
     const s=await call('sessions/'+sessionId,'GET');if(mine!==run)return;errors=0;
     if(s.state==='failed'){stop();state.textContent='Tablet could not start video: '+(s.error||'unknown error');return}
     if(s.state==='answered'&&!answered){answered=true;state.textContent='Connecting…';await peer.setRemoteDescription({type:'answer',sdp:s.sdp})}
     if(!answered&&Date.now()>deadline){stop();state.textContent='The tablet did not respond. Confirm that it is online with the camera screen open.';return}
    }catch(ex){
     if(mine!==run)return;
     if(++errors>=3){stop();state.textContent='Live view ended: '+ex.message;return}
    }
    timer=setTimeout(poll,answered?config.keepalive_seconds*1000:1000);
   };
   await sleep(500);await poll();
  }
  btn(actions,'Start live view',start);
  btn(actions,'Stop',async()=>{stop();state.textContent='Stopped'},'ghost');
 }
 window.addEventListener('pagehide',stop);
 return{render,stop};
})();
