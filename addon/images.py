# SPDX-License-Identifier: GPL-3.0-or-later
import base64
import json
import struct
import zlib
import bpy
import numpy as np

def png(pixels):
    h,w=pixels.shape[:2]
    def chunk(tag,payload):
        return struct.pack('>I',len(payload))+tag+payload+struct.pack('>I',zlib.crc32(tag+payload))
    rows=np.zeros((h,w*4+1),dtype=np.uint8)
    rows[:,1:]=pixels.reshape(h,-1)
    raw=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(rows.tobytes(),7))+chunk(b'IEND',b'')
    return 'data:image/png;base64,'+base64.b64encode(raw).decode('ascii')

def process_images(data,s,directory,read,add,stats):
    images=data['images']
    stats['imageBytesBefore']=sum(len(x)*3//4 for x in images)
    limit={'MOBILE':1024,'DESKTOP':2048,'ORIGINAL':0}[s.preset] if s.resize else 0
    atlas=s.atlas and s.merge_materials and s.preset!='ORIGINAL'
    pixels={}
    stats['resized']=0
    for i,item in enumerate(images):
        if not (limit or atlas):break
        head,b64=item.split(',',1)
        file=directory/('img_'+str(i)+'.'+head.split('/')[1].split(';')[0])
        file.write_bytes(base64.b64decode(b64))
        im=bpy.data.images.load(str(file),check_existing=False)
        try:
            im.colorspace_settings.name='Non-Color'
            im.alpha_mode='CHANNEL_PACKED'
            w,h=im.size
            if not w or not h:raise ValueError('Could not read embedded image')
            rescale=limit and max(w,h)>limit
            if rescale:
                factor=limit/max(w,h)
                w,h=max(1,round(w*factor)),max(1,round(h*factor))
                im.scale(w,h);stats['resized']+=1
            if rescale or (atlas and max(w,h)<=1024):
                buf=np.empty(w*h*4,dtype=np.float32)
                im.pixels.foreach_get(buf)
                arr=np.rint(buf.reshape(h,w,4)[::-1].clip(0,1)*255).astype(np.uint8)
                if rescale:images[i]=png(arr)
                if atlas and max(w,h)<=1024:pixels[i]=arr
        finally:bpy.data.images.remove(im)
    mats=data['materials'];textures=data['textures']
    if atlas:
        # Only pack opaque, non-repeating, UV0-only base maps with compatible shaders.
        groups={}
        for mi,m in enumerate(mats):
            p=m.get('pbrMetallicRoughness',{})
            ref=p.get('baseColorTexture')
            if not ref or set(ref)!={'index'} and not (set(ref)=={'index','texCoord'} and ref['texCoord']==0):continue
            tex=textures[ref['index']]
            if tex['source'] not in pixels or m.get('alphaMode','OPAQUE')!='OPAQUE':continue
            if any(k in m for k in ('normalTexture','occlusionTexture','emissiveTexture','extensions','extras')) or 'metallicRoughnessTexture' in p:continue
            parts=[part for mesh in data['meshes'] for part in mesh['parts'] if part['material']==mi]
            if not parts or any('uv' not in part['attrs'] or part['morphs'] for part in parts):continue
            uvs=[read(part['attrs']['uv']) for part in parts]
            if any(uv.min()<0 or uv.max()>1 for uv in uvs):continue
            sig=json.dumps([{k:v for k,v in m.items() if k not in ('name','pbrMetallicRoughness')},
                            {k:v for k,v in p.items() if k!='baseColorTexture'},tex.get('sampler')],sort_keys=True)
            groups.setdefault(sig,[]).append((mi,parts,tex))
        for group in groups.values():
            if len(group)<2:continue
            gap=8;maxsize=1024 if s.preset=='MOBILE' else 2048
            tiles=[];x=y=row=0
            for mi,parts,tex in group:
                arr=pixels[tex['source']]
                h,w=arr.shape[:2]
                if x+w+2*gap>maxsize:y+=row;x=row=0
                if w+2*gap>maxsize or y+h+2*gap>maxsize:continue
                tiles.append((mi,parts,x,y,arr))
                x+=w+2*gap;row=max(row,h+2*gap)
            if len(tiles)<2:continue
            width=max(x+a.shape[1]+2*gap for _,_,x,y,a in tiles)
            height=max(y+a.shape[0]+2*gap for _,_,x,y,a in tiles)
            out=np.zeros((height,width,4),np.uint8)
            for mi,parts,x,y,arr in tiles:
                h,w=arr.shape[:2]
                out[y:y+h+2*gap,x:x+w+2*gap]=np.pad(arr,((gap,gap),(gap,gap),(0,0)),mode='edge')
                for part in parts:
                    uv=read(part['attrs']['uv'])
                    part['attrs']['uv']=add((uv*[w,h]+[x+gap,y+gap])/[width,height])
                mats[mi]['pbrMetallicRoughness']['baseColorTexture']={'index':len(textures)}
            textures.append({**group[0][2],'source':len(images)})
            images.append(png(out));stats['atlased']+=len(tiles)
    # Keep only referenced textures. Unify identical images and sampler combinations.
    kept=[];new=[];sources={};lookup={}
    def visit(item):
        if isinstance(item,list):
            for x in item:visit(x)
        if isinstance(item,dict):
            for k,v in item.items():
                if k.endswith('Texture') and isinstance(v,dict) and 'index' in v:
                    spec=dict(textures[v['index']]);img=images[spec['source']]
                    if img not in sources:sources[img]=len(kept);kept.append(img)
                    spec['source']=sources[img]
                    sig=json.dumps(spec,sort_keys=True)
                    if sig not in lookup:lookup[sig]=len(new);new.append(spec)
                    v['index']=lookup[sig]
                elif k!='extras':visit(v)
    visit(mats)
    data['textures']=new;data['images']=kept
    stats['imageBytesAfter']=sum(len(x)*3//4 for x in kept)
