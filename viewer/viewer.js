import * as T from 'three';
import { OrbitControls } from 'orbit';
import {buildModel,disposeModel,updateLOD} from 'runtime';
const sample=__SAMPLE__,copies=__COPIES__;
const $=k=>document.getElementById(k),stage=$('stage'),scene=new T.Scene(),camera=new T.PerspectiveCamera(35,1,.01,1000);
const renderer=new T.WebGLRenderer({antialias:true,alpha:true});
renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.toneMapping=T.ACESFilmicToneMapping;renderer.toneMappingExposure=1.06;
stage.append(renderer.domElement);
const controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=true;controls.autoRotateSpeed=1.8;
scene.add(new T.HemisphereLight(0xf4fbff,0xc5bcab,1.62));
function light(x,y,z,power,color){let d=new T.DirectionalLight(color,power);d.position.set(x,y,z);scene.add(d)}
light(-4,7,4,2.45,0xfff4dd);light(3,2,-5,3,0xd8f6ff);light(5,0,2,.83,0xedfaff);
const grid=new T.GridHelper(18,36,0x839895,0xa0b0ad);grid.material.transparent=true;grid.material.opacity=.35;
scene.add(grid);
const c=document.createElement('canvas');c.width=c.height=128;
const ctx=c.getContext('2d'),shade=ctx.createRadialGradient(64,64,0,64,64,64);
shade.addColorStop(0,'#17343696');shade.addColorStop(.5,'#1b36384d');shade.addColorStop(1,'#1f393900');
ctx.fillStyle=shade;ctx.fillRect(0,0,128,128);
const shadow=new T.Mesh(new T.PlaneGeometry(1,1),new T.MeshBasicMaterial({map:new T.CanvasTexture(c),transparent:true,depthWrite:false}));
shadow.rotation.x=-Math.PI/2;scene.add(shadow);
let model,helper,mixer,span=1,playing=true,elapsed=0,duration=1,center=new T.Vector3(),size=new T.Vector3(),request=0;
function resize(){
 const w=stage.clientWidth,h=stage.clientHeight;renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix()
}
new ResizeObserver(resize).observe(stage);resize();
function fit(){
 const dist=(Math.max(size.y,size.x/camera.aspect)*.724/Math.tan(camera.fov*Math.PI/360)+size.z*.49)||span*2;
 camera.near=span*.002;camera.far=span*250;camera.updateProjectionMatrix();
 camera.position.set(.48,.28,1).normalize().multiplyScalar(dist).add(center);controls.target.copy(center);
 controls.minDistance=span*.07;controls.maxDistance=span*70;controls.update();
}
function display(){
 model?.traverse(o=>{if(o.isMesh)o.material.wireframe=$('wire').checked});
 if(helper)helper.visible=$('bones').checked;
 controls.autoRotate=$('spin').checked;grid.visible=$('grid').checked;
}
function play(flag){playing=flag;$('toggle').textContent=flag?'Pause':'Play'}
function select(){
 mixer.stopAllAction();const selection=$('clip').value;
 let clips=selection==='all'?model.animations:[model.animations[+selection]];
 duration=Math.max(.001,...clips.map(c=>c.duration));
 for(const a of clips)mixer.clipAction(a).play();
 elapsed=0;mixer.setTime(0);play(true)
}
let active,activeSize,level=0,hasLevels=false;
const short=n=>n>=1048576?(n/1048576).toFixed(1)+' MiB':Math.ceil(n/1024)+' KiB';
function chooseLevel(value){
 level=value;
 for(const b of $('levels').children)b.setAttribute('aria-pressed',String(+b.dataset.level===value));
}
for(const b of $('levels').children)b.onclick=()=>chooseLevel(+b.dataset.level);
async function show(data,sampleMode=false,bytes=0,override){
 $('loadnote').textContent='Reading buffers…';
 const current=++request;
 const next=await buildModel(T,data,{instances:override});
 if(current!==request){disposeModel(next);return}
 if(model){mixer.stopAllAction();scene.remove(model,helper);helper.dispose();disposeModel(model)}
 active=data;activeSize=bytes||new Blob([JSON.stringify(data)]).size;
 const st=data.stats;
 $('loadnote').textContent=st?st.preset.toLowerCase()+' preset':'Legacy export';
 $('reset').setAttribute('aria-pressed',String(data===sample));$('copies').setAttribute('aria-pressed',String(data===copies));
 $('size').textContent=short(activeSize);
 $('batchbox').hidden=!st?.duplicates;
 $('batch').checked=override??!!data.instance;
 hasLevels=!!st&&st.triangles[2]<st.triangles[0];
 $('levels').hidden=!hasLevels;chooseLevel(0);
 const notes=[];
 if(st){
  if(st.compressedBytes<st.originalBytes)notes.push(Math.round(100*(1-st.compressedBytes/st.originalBytes))+'% smaller numeric buffers');
  if(st.keysBefore>st.keysAfter)notes.push((st.keysBefore-st.keysAfter).toLocaleString()+' keys removed');
  if(st.duplicates)notes.push(st.duplicates+' repeated objects');
  if(st.atlased)notes.push(st.atlased+' maps atlased');
 }
 $('savings').textContent=notes.join(' · ');
 model=next;scene.add(model);model.updateMatrixWorld(true);
 helper=new T.SkeletonHelper(model);helper.onBeforeRender=()=>extraCalls++;helper.renderOrder=10;helper.material.depthTest=false;scene.add(helper);
 let tri=0,bones=0,keys=0;const mats=new Set();
 model.traverse(o=>{
  if(o.isBone)bones++;
  if(o.isMesh){tri+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;mats.add(o.material);keys+=o.morphTargetInfluences?.length||0}
 });
 const bounds=new T.Box3().setFromObject(model,true);bounds.getCenter(center);bounds.getSize(size);
 span=Math.max(size.x,size.y,size.z,.001);
 const floor=data===sample?0:bounds.min.y-.002*span;
 grid.scale.setScalar(span/3);grid.position.set(center.x,floor,center.z);
 shadow.visible=data!==copies;shadow.position.copy(grid.position);shadow.position.y+=.001*span;shadow.scale.set(Math.max(size.x*1.35,.28*span),Math.max(size.z*1.8,.5*span),1);
 $('name').textContent=data.name||'Model';$('stats').replaceChildren();
 for(let [key,n] of Object.entries({Materials:mats.size,Images:data.images.length,Bones:bones,Clips:model.animations.length})){
  const l=document.createElement('span'),v=document.createElement('b');l.textContent=key;v.textContent=n.toLocaleString('en-US');$('stats').append(l,v)
 }
 $('notice').textContent=data.warnings?.length?'Fallback materials for '+data.warnings.join(', '):'';
 $('bones').disabled=!bones;
 mixer=new T.AnimationMixer(model);$('clip').replaceChildren();$('playback').hidden=!model.animations.length;
 if(model.animations.length){
  if(model.animations.length>1)$('clip').add(new Option('Play all clips together','all'));
  model.animations.forEach((a,i)=>$('clip').add(new Option(a.name+'  ·  '+a.duration.toFixed(2)+' s',i)));
  $('clip').value=sampleMode?'all':'0';select()
 }else play(false);
 fit();display();
}
async function openFile(file){
 try{
  if(!file)return;
  let s=(await file.text()).trim();
  if(!s.startsWith('{')){
    const prefix='const asset=',start=s.lastIndexOf('\n'+prefix),end=s.lastIndexOf(';\nexport const createModel=');
    if(start<0||end<start)throw Error('Choose a MeshScript module or JSON export.');
    s=s.slice(start+prefix.length+1,end);
  }
  const data=JSON.parse(s);
  if(![1,2].includes(data.version)||!Array.isArray(data.images)||data.images.some(i=>!/^data:image\/(png|jpeg|webp);base64,/.test(i)))throw Error('Unrecognized MeshScript data.');
  await show(data,false,file.size)
 }catch(e){$('loadnote').textContent='';$('notice').textContent=e.message}
}
$('file').onchange=e=>{openFile(e.target.files[0]);e.target.value=''};
window.ondragover=e=>{e.preventDefault();document.body.classList.add('drop')};
window.ondragleave=()=>document.body.classList.remove('drop');
window.ondrop=e=>{e.preventDefault();window.ondragleave();openFile(e.dataTransfer.files[0])};
$('batch').onchange=()=>show(active,active===sample,activeSize,$('batch').checked);
$('copies').onclick=()=>show(copies);
$('reset').onclick=()=>show(sample,true);$('fit').onclick=fit;$('clip').onchange=select;
$('toggle').onclick=()=>play(!playing);
$('seek').oninput=()=>{play(false);elapsed=duration*Number($('seek').value);mixer.setTime(Math.min(elapsed,duration-.0001))};
for(const k of ['grid','wire','bones','spin'])$(k).onchange=display;
let extraCalls=0,extraTriangles=0;
grid.onBeforeRender=()=>extraCalls++;
shadow.onBeforeRender=()=>{extraCalls++;extraTriangles+=2};
const timer=new T.Clock();
let prevTri=-1,prevCalls=-1;
renderer.setAnimationLoop(()=>{
 const dt=Math.min(timer.getDelta(),.1);controls.update(dt);
 if(playing&&mixer){mixer.update(dt);elapsed=(elapsed+dt)%duration;$('seek').value=elapsed/duration}
 if(model&&hasLevels)updateLOD(model,camera,level);
 extraCalls=extraTriangles=0;renderer.render(scene,camera);
 const calls=Math.max(0,renderer.info.render.calls-extraCalls);
 const tri=Math.max(0,renderer.info.render.triangles-extraTriangles);
 if(tri!==prevTri){$('tri').textContent=tri.toLocaleString('en-US');prevTri=tri}
 if(calls!==prevCalls){$('draw').textContent=calls;prevCalls=calls}
});
show(sample,true).catch(e=>$('notice').textContent=e.message);
