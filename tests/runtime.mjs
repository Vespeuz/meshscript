import * as T from 'three';
import assert from 'node:assert/strict';
import {buildModel,disposeModel,updateLOD} from '../addon/runtime.mjs';
const release=disposeModel;
import fs from 'node:fs';
const read=name=>JSON.parse(fs.readFileSync('viewer/demo/'+name+'.json'));
function meshes(model){const a=[];model.traverse(o=>{if(o.isMesh)a.push(o)});return a}
const stat=model=>meshes(model).reduce((n,m)=>n+m.geometry.index.count/3*(m.count||1),0);
const pip=read("Pip"); const create=(T,opts)=>buildModel(T,pip,opts);
const a=await create(T,{textures:false}),b=await create(T,{textures:false});
assert.equal(meshes(a)[0].geometry,meshes(b)[0].geometry);
assert.notEqual(meshes(a)[0].material,meshes(b)[0].material);
assert.notEqual(meshes(a)[0].skeleton,meshes(b)[0].skeleton);
let disposed=0;meshes(a)[0].geometry.addEventListener('dispose',()=>disposed++);
release(a);assert.equal(disposed,0);release(b);assert.equal(disposed,1);
for(const name of ['Pip','Copies']){
 const data=read(name),model=await buildModel(T,data,{textures:false});
 const cam=new T.PerspectiveCamera();
 console.log(name,meshes(model).length,'draws',stat(model),'triangles');
 for(let l=0;l<3;l++){updateLOD(model,cam,l);assert.equal(stat(model),data.stats.triangles[l])}
 if(name==='Copies'){
   assert.equal(meshes(model).length,1);assert.equal(meshes(model)[0].count,100);
   cam.position.z=50;updateLOD(model,cam);assert.equal(stat(model),data.stats.triangles[2]);
   const plain=await buildModel(T,data,{instances:false});assert.equal(meshes(plain).length,100);disposeModel(plain);
 }
 else{
  const mix=new T.AnimationMixer(model);
  for(const clip of model.animations)mix.clipAction(clip).play();
  mix.setTime(44/24);model.updateMatrixWorld(true);
  const eye=meshes(model).find(m=>m.morphTargetInfluences);
  assert(eye.morphTargetInfluences[0]>.99);
  const bounds=new T.Box3().setFromObject(model,true);
  console.log('bounds',bounds.max.toArray());
  assert(Math.abs(bounds.max.y-3.08647)<.002);
 }
 disposeModel(model)
}
console.log('PASS')
