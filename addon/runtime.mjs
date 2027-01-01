// MeshScript runtime | MIT | Copyright 2027 MeshScript contributors
/* Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE. */
// Pass the same Three.js namespace your renderer uses. No global state.
export async function buildModel(T, data, options = {}) {
  if (data.version !== 1) throw new Error('Unsupported MeshScript version');
  const types = {5120:Int8Array,5121:Uint8Array,5122:Int16Array,5123:Uint16Array,5125:Uint32Array,5126:Float32Array};
  const arrays = data.arrays.map(([kind,width,norm,text]) => {
    const raw = atob(text), bytes = new Uint8Array(raw.length);
    for (let i=0;i<raw.length;i++) bytes[i]=raw.charCodeAt(i);
    return new T.BufferAttribute(new types[kind](bytes.buffer),width,norm);
  });
  const root = new T.Group();
  root.name = options.name || (data.name || 'Asset') + '_Root';
  root.userData.meshScriptWarnings = data.warnings;
  const wraps = {33071:T.ClampToEdgeWrapping,33648:T.MirroredRepeatWrapping,10497:T.RepeatWrapping};
  const textures = new Map(), pending = [], materials = new Map(), geometry = new Map();
  function texture(ref,srgb=false) {
    if (!ref || options.textures===false) return null;
    const key = JSON.stringify([ref,srgb]);
    if (textures.has(key)) return textures.get(key);
    const spec = data.textures[ref.index], sampler = data.samplers[spec.sampler] || {};
    const xf = ref.extensions?.KHR_texture_transform || {};
    const tex = new T.Texture();
    tex.flipY=false; tex.channel=xf.texCoord ?? ref.texCoord ?? 0;
    tex.wrapS=wraps[sampler.wrapS] ?? T.RepeatWrapping;
    tex.wrapT=wraps[sampler.wrapT] ?? T.RepeatWrapping;
    if (xf.offset) tex.offset.fromArray(xf.offset);
    if (xf.scale) tex.repeat.fromArray(xf.scale);
    tex.rotation=xf.rotation || 0;
    if (srgb) tex.colorSpace=T.SRGBColorSpace;
    const filters={9728:T.NearestFilter,9729:T.LinearFilter,9984:T.NearestMipmapNearestFilter,
      9985:T.LinearMipmapNearestFilter,9986:T.NearestMipmapLinearFilter,9987:T.LinearMipmapLinearFilter};
    if (sampler.magFilter) tex.magFilter=filters[sampler.magFilter];
    if (sampler.minFilter) tex.minFilter=filters[sampler.minFilter];
    pending.push(new T.ImageLoader().loadAsync(data.images[spec.source]).then(image=>{
      tex.image=image;tex.needsUpdate=true;
    }));
    textures.set(key,tex);
    return tex;
  }
  function material(index,colors) {
    const key=index+':'+colors;
    if (materials.has(key)) return materials.get(key);
    const src=data.materials[index] || {}, p=src.pbrMetallicRoughness || {};
    const unlit=src.extensions?.KHR_materials_unlit;
    const m=unlit?new T.MeshBasicMaterial():new T.MeshStandardMaterial();
    m.name=src.name || 'Default';m.userData={...src.extras};
    m.vertexColors=colors;
    const color=p.baseColorFactor || [1,1,1,1];
    m.color.fromArray(color);m.opacity=color[3];m.map=texture(p.baseColorTexture,true);
    if (src.doubleSided) m.side=T.DoubleSide;
    if (src.alphaMode==='BLEND') {m.transparent=true;m.depthWrite=false}
    if (src.alphaMode==='MASK') m.alphaTest=src.alphaCutoff ?? .5;
    if (!unlit) {
      m.roughness=p.roughnessFactor ?? 1;m.metalness=p.metallicFactor ?? (index==null?0:1);
      m.roughnessMap=m.metalnessMap=texture(p.metallicRoughnessTexture);
      m.normalMap=texture(src.normalTexture);
      m.normalScale.setScalar(src.normalTexture?.scale ?? 1);
      m.aoMap=texture(src.occlusionTexture);m.aoMapIntensity=src.occlusionTexture?.strength ?? 1;
      m.emissive.fromArray(src.emissiveFactor || [0,0,0]);
      m.emissiveIntensity=src.extensions?.KHR_materials_emissive_strength?.emissiveStrength ?? 1;
      m.emissiveMap=texture(src.emissiveTexture,true);
    }
    materials.set(key,m);return m;
  }
  function makeGeometry(part) {
    if (geometry.has(part)) return geometry.get(part);
    const g=new T.BufferGeometry();
    for (const [key,id] of Object.entries(part.attrs)) g.setAttribute(key,arrays[id]);
    if (part.index!=null) g.setIndex(arrays[part.index]);
    if (!g.attributes.normal) g.computeVertexNormals();
    for (const key of ['position','normal']) {
      if (part.morphs.some(x=>x[key]!=null)) {
        g.morphAttributes[key]=part.morphs.map(x=>x[key]!=null?arrays[x[key]]:
          new T.BufferAttribute(new Float32Array(g.attributes.position.count*3),3));
      }
    }
    g.morphTargetsRelative=true;
    g.computeBoundingBox();g.computeBoundingSphere();geometry.set(part,g);
    return g;
  }
  const bones=new Set(data.skins.flatMap(s=>s.joints));
  const nodes=data.nodes.map((n,i)=>{
    const node=bones.has(i)?new T.Bone():new T.Group();
    node.name=n.name || 'Node_'+i;node.userData={...n.extras};
    if (n.matrix) new T.Matrix4().fromArray(n.matrix).decompose(node.position,node.quaternion,node.scale);
    if (n.translation) node.position.fromArray(n.translation);
    if (n.rotation) node.quaternion.fromArray(n.rotation);
    if (n.scale) node.scale.fromArray(n.scale);
    return node;
  });
  const pieces=nodes.map(()=>[]);
  data.nodes.forEach((n,i)=>{
    for (const c of n.children||[]) nodes[i].add(nodes[c]);
    if (n.mesh==null) return;
    const spec=data.meshes[n.mesh];
    spec.parts.forEach((p,j)=>{
      const geo=makeGeometry(p), mat=material(p.material,!!geo.attributes.color);
      const mesh=n.skin!=null?new T.SkinnedMesh(geo,mat):new T.Mesh(geo,mat);
      mesh.name=spec.name+'__'+j;mesh.castShadow=mesh.receiveShadow=options.shadows!==false;
      if (mesh.morphTargetInfluences) {
        const w=n.weights || spec.weights;
        mesh.morphTargetInfluences.forEach((_,k)=>{
          mesh.morphTargetInfluences[k]=w[k] ?? 0;
          if (spec.names[k]) mesh.morphTargetDictionary[spec.names[k]]=k;
        });
      }
      nodes[i].add(mesh);pieces[i].push(mesh);
    });
  });
  for (const i of data.roots) root.add(nodes[i]);
  root.updateMatrixWorld(true);
  const skins=data.skins.map(s=>{
    const inv=arrays[s.inverseBindMatrices]?.array;
    return new T.Skeleton(s.joints.map(i=>nodes[i]),s.joints.map((_,k)=>
      inv?new T.Matrix4().fromArray(inv,k*16):new T.Matrix4()));
  });
  data.nodes.forEach((n,i)=>{
    if (n.skin==null) return;
    for (const mesh of pieces[i]) {
      mesh.normalizeSkinWeights();mesh.bind(skins[n.skin],new T.Matrix4());
      mesh.frustumCulled=false;
    }
  });
  // Three.js expects a custom interpolant for Hermite samples with two tangents.
  class Cubic extends T.Interpolant {
    copySampleValue_(i){const n=this.valueSize;for(let k=0;k<n;k++) this.resultBuffer[k]=this.sampleValues[(3*i+1)*n+k];return this.resultBuffer}
    interpolate_(i,t0,t,t1){
      const n=this.valueSize,v=this.sampleValues,r=this.resultBuffer,d=t1-t0,x=(t-t0)/d,x2=x*x,x3=x2*x;
      const a=(3*i-2)*n,b=(3*i+1)*n;
      for(let k=0;k<n;k++) r[k]=(2*x3-3*x2+1)*v[a+k]+(x3-2*x2+x)*d*v[a+n+k]+
        (3*x2-2*x3)*v[b+k]+(x3-x2)*d*v[b-n+k];
      if(this.rot) new T.Quaternion().fromArray(r).normalize().toArray(r);
      return r;
    }
  }
  root.animations=data.clips.map(clip=>{
    const tracks=[];
    for(const [id,path,t,v,mode] of clip.tracks){
      const prop={translation:'position',rotation:'quaternion',scale:'scale',weights:'morphTargetInfluences'}[path];
      if(!prop) continue;
      const Track=path==='rotation'?T.QuaternionKeyframeTrack:path==='weights'?T.NumberKeyframeTrack:T.VectorKeyframeTrack;
      for(const node of path==='weights'?pieces[id]:[nodes[id]]){
        const track=new Track(node.uuid+'.'+prop,arrays[t].array,arrays[v].array,
          mode==='STEP'?T.InterpolateDiscrete:T.InterpolateLinear);
        if(mode==='CUBICSPLINE'){
          track.createInterpolant=function(result){
            const ip=new Cubic(this.times,this.values,this.getValueSize()/3,result);ip.rot=path==='rotation';return ip;
          };
          track.createInterpolant.isInterpolantFactoryMethodGLTFCubicSpline=true;
        }
        tracks.push(track);
      }
    }
    return new T.AnimationClip(clip.name,-1,tracks);
  });
  await Promise.all(pending);
  for(const m of materials.values()) options.onMaterial?.(m);
  return root;
}

// Dispose only after removing the instance from your scene and stopping its mixer.
export function disposeModel(root) {
  const resources=new Set();
  root.traverse(o=>{
    if(o.geometry) resources.add(o.geometry);
    if(o.skeleton) resources.add(o.skeleton);
    if(o.material) for(const m of [o.material].flat()){
      resources.add(m);
      for(const x of Object.values(m)) if(x?.isTexture) resources.add(x);
    }
  });
  for(const item of resources) item.dispose();
}

