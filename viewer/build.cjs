const fs=require('fs'),es=require('esbuild');
const read=p=>fs.readFileSync(p,'utf8').replace(/\r\n/g,'\n');
const src=read('viewer.js').replace('(await file.text()).trim()',String.raw`(await file.text()).replace(/\r\n/g,'\n').trim()`).replace('__SAMPLE__',()=>read('demo/Pip.json'));
es.build({entryPoints:['viewer'],plugins:[{name:'local',setup(b){
 b.onResolve({filter:/.*/},a=>({namespace:'local',path:({orbit:'../node_modules/three/examples/jsm/controls/OrbitControls.js',three:'../node_modules/three/build/three.module.js',runtime:'../addon/runtime.mjs'})[a.path] || (a.path==='viewer'?'viewer':'../node_modules/three/build/'+a.path)}));
 b.onLoad({filter:/.*/,namespace:'local'},a=>({contents:a.path==='viewer'?src:read(a.path),loader:'js'}))
}}],bundle:true,write:false,format:'iife',minify:true,legalComments:'none'}).then(r=>{
 fs.writeFileSync('../docs/index.html',read('viewer.html').replace('/*APP*/',()=>r.outputFiles[0].text.replace(/<\/script/gi,'<\\/script'))+'\n<!--\n'+read('../node_modules/three/LICENSE')+'\n'+read('addon/runtime.mjs').split('// Pass')[0]+'\n-->')
})
