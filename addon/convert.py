# SPDX-License-Identifier: GPL-3.0-or-later
"""Convert Blender's temporary uncompressed interchange data to MeshScript arrays."""
import base64
import json
from pathlib import Path
from urllib.parse import unquote

SIZES = {5120:1, 5121:1, 5122:2, 5123:2, 5125:4, 5126:4}
WIDTH = {'SCALAR':1, 'VEC2':2, 'VEC3':3, 'VEC4':4, 'MAT4':16}
ATTR = {'POSITION':'position', 'NORMAL':'normal', 'TANGENT':'tangent',
        'COLOR_0':'color', 'JOINTS_0':'skinIndex', 'WEIGHTS_0':'skinWeight',
        'TEXCOORD_0':'uv','TEXCOORD_1':'uv1','TEXCOORD_2':'uv2','TEXCOORD_3':'uv3'}

def encode(data):
    return base64.b64encode(data).decode('ascii')

def convert(path):
    doc = json.loads(path.read_text(encoding='utf8'))
    def resource(uri):
        if uri.startswith('data:'):
            return base64.b64decode(uri.split(',',1)[1])
        p = (path.parent / unquote(uri)).resolve()
        if not p.is_relative_to(path.parent.resolve()):
            raise ValueError("Unexpected external path in temporary export")
        return p.read_bytes()
    buffers = [resource(b['uri']) for b in doc.get('buffers',[])]
    def view(i):
        v = doc['bufferViews'][i]
        start = v.get('byteOffset',0)
        return memoryview(buffers[v['buffer']])[start:start+v['byteLength']]
    def extract(a, size, count):
        i = a['bufferView']
        raw = view(i)
        stride = doc['bufferViews'][i].get('byteStride',size)
        off = a.get('byteOffset',0)
        if stride==size:
            return raw[off:off+size*count]
        return b''.join(raw[x:x+size] for x in range(off,off+count*stride,stride))
    arrays = []
    for a in doc.get('accessors',[]):
        t, width, count = a['componentType'], WIDTH[a['type']], a['count']
        size = SIZES[t]*width
        raw = extract(a,size,count) if 'bufferView' in a else bytes(count*size)
        if 'sparse' in a:
            raw = bytearray(raw)
            sp = a['sparse']
            step = SIZES[sp['indices']['componentType']]
            indices = extract(sp['indices'],step,sp['count'])
            values = extract(sp['values'],size,sp['count'])
            for k in range(sp['count']):
                idx = int.from_bytes(indices[k*step:(k+1)*step],'little')
                raw[idx*size:(idx+1)*size] = values[k*size:(k+1)*size]
        if len(raw)!=size*count:
            raise ValueError("Truncated mesh buffer")
        arrays.append([t,width,a.get('normalized',False),encode(raw)])
    images = []
    for image in doc.get('images',[]):
        uri = image.get('uri','')
        data = resource(uri) if uri else view(image['bufferView'])
        mime = image.get('mimeType') or ('image/jpeg' if bytes(data[:2])==b'\xff\xd8' else 'image/webp' if bytes(data[:4])==b'RIFF' else 'image/png')
        images.append('data:'+mime+';base64,'+encode(data))
    def attrs(a):
        return {ATTR[key]:val for key,val in a.items() if key in ATTR}
    meshes = []
    for m in doc.get('meshes',[]):
        parts = []
        for p in m['primitives']:
            if p.get('mode',4)!=4:
                raise ValueError("Export triangle meshes only")
            parts.append(dict(attrs=attrs(p['attributes']), index=p.get('indices'),
                              material=p.get('material'), morphs=[attrs(x) for x in p.get('targets',[])]))
        meshes.append(dict(name=m.get('name','Mesh'),parts=parts,weights=m.get('weights',[]),
                           names=m.get('extras',{}).get('targetNames',[])))
    if not meshes:
        raise ValueError("No meshes found. Check the export scope and object visibility")
    clips = []
    for a in doc.get('animations',[]):
        tracks = []
        for ch in a['channels']:
            target = ch['target']
            if 'node' not in target:
                continue
            s = a['samplers'][ch['sampler']]
            tracks.append([target['node'],target['path'],s['input'],s['output'],s.get('interpolation','LINEAR')])
        if tracks:
            clips.append(dict(name=a.get('name','Clip'),tracks=tracks))
    for texture in doc.get('textures',[]):
        webp=texture.get('extensions',{}).pop('EXT_texture_webp',None)
        if webp and 'source' not in texture:
            texture['source']=webp['source']
        if 'source' not in texture:
            raise ValueError('Unsupported image type. Convert the source to PNG or JPEG')
    warnings = sorted(set(doc.get('extensionsUsed',[]))-{'EXT_texture_webp','KHR_materials_unlit','KHR_texture_transform','KHR_materials_emissive_strength'})
    return dict(version=1, arrays=arrays, images=images, meshes=meshes, clips=clips,
                roots=doc['scenes'][doc.get('scene',0)].get('nodes',[]), warnings=warnings,
                **{k:doc.get(k,[]) for k in ('nodes','skins','materials','textures','samplers')})
