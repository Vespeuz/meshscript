# SPDX-License-Identifier: GPL-3.0-or-later
"""Operate on export buffers only. Source meshes and animation are never edited."""
import base64
import json
import zlib
import numpy as np
from .images import process_images

DT = {5120:'i1',5121:'u1',5122:'<i2',5123:'<u2',5125:'<u4',5126:'<f4'}
def key(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'))

def reduce_track(t, v, eps):
    # Retain the most significant sample in every interval exceeding the error budget.
    if len(t)<3 or len(t)>100000: return np.arange(len(t))
    keep = {0,len(t)-1}
    todo = [(0,len(t)-1)]
    while todo:
        a,b = todo.pop()
        if b-a<2 or t[b]<=t[a]: continue
        u = (t[a+1:b]-t[a]) / (t[b]-t[a])
        gap = np.abs(v[a+1:b]-(v[a]+u[:,None]*(v[b]-v[a]))).max(axis=1)
        i = gap.argmax()
        if gap[i]>eps:
            k=a+1+int(i)
            keep.add(k)
            todo.extend(((a,k),(k,b)))
    return sorted(keep)

def simplify(pos,faces,grid,joints=None):
    # Weld only within a spatial cell. Preserve open boundaries and attribute seams.
    tri=faces.reshape(-1,3).astype(np.int64)
    scale=np.ptp(pos,axis=0).max()
    if len(tri)<48 or scale<=0: return faces
    edges=np.sort(np.concatenate((tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]])),axis=1)
    edge,count=np.unique(edges,axis=0,return_counts=True)
    protected=np.unique(edge[count!=2])
    cells=np.floor((pos-pos.min(axis=0))*grid/scale+.5).astype(np.int64)
    if joints is not None: cells=np.column_stack((cells,joints))
    cells[protected,0]=-1-protected
    _,ids,inverse=np.unique(cells,axis=0,return_index=True,return_inverse=True)
    remap=ids[inverse.reshape(-1)]
    reduced=remap[tri]
    a,b,c=reduced.T
    valid=(a!=b)&(b!=c)&(a!=c)
    res=reduced[valid]
    if len(res)<max(8,len(tri)*.08) or len(res)>=len(tri)*.98: return faces
    return res.reshape(-1,1).astype(faces.dtype)

def optimize(data,settings,directory):
    mobile=settings.preset=='MOBILE'
    faithful=settings.preset=='ORIGINAL'
    raw=data.pop('arrays')
    cache={}
    def read(i):
        if i not in cache:
            typ,w,_,s=raw[i]
            cache[i]=np.frombuffer(base64.b64decode(s),dtype=DT[typ]).reshape(-1,w)
        return cache[i]
    def add(a,typ=5126,norm=False):
        a=np.asarray(a,dtype=DT[typ])
        i=len(raw);raw.append([typ,a.shape[1],norm,None]);cache[i]=a
        return i
    parts=[p for m in data['meshes'] for p in m['parts']]
    stats=dict(preset=settings.preset,originalBytes=sum(len(x[3])//4*3-x[3].count('=') for x in raw),
               keysBefore=0,keysAfter=0,duplicates=0,atlased=0,materialsMerged=0,
               compressedBytes=0,quantized=0,triangles=[0,0,0],calls=0,jointsRemoved=0)
    process_images(data,settings,directory,read,add,stats)
    if settings.merge_materials and not faithful:
        unique={}; mats=[]
        for p in parts:
            if p['material'] is None:continue
            mat=data['materials'][p['material']]
            sig=key({k:v for k,v in mat.items() if k!='name'})
            if sig not in unique:
                unique[sig]=len(mats);mats.append(mat)
            p['material']=unique[sig]
        stats['materialsMerged']=len(data['materials'])-len(mats)
        data['materials']=mats
        # Merge compatible primitives using the same material within one mesh.
        for mesh in data['meshes']:
            groups={}
            for p in mesh['parts']:
                if p['morphs'] or p['index'] is None:continue
                sig=(p['material'],tuple(sorted((k,*raw[i][:3]) for k,i in p['attrs'].items())))
                groups.setdefault(sig,[]).append(p)
            for group in groups.values():
                if len(group)<2:continue
                base=group[0]
                indices=[];offset=0
                for p in group:
                    indices.append(read(p['index']).astype(np.uint32)+offset)
                    offset+=len(read(p['attrs']['position']))
                for name,i in base['attrs'].items():
                    base['attrs'][name]=add(np.concatenate([read(p['attrs'][name]) for p in group]),raw[i][0],raw[i][2])
                base['index']=add(np.concatenate(indices),5123 if offset<65536 else 5125)
                mesh['parts']=[p for p in mesh['parts'] if all(p is not old for old in group[1:])]
    if settings.prune and not faithful:
        # Only compact palettes whose mesh is not reused by another skeleton.
        for si,skin in enumerate(data['skins']):
            ids={n['mesh'] for n in data['nodes'] if n.get('skin')==si and 'mesh' in n}
            if not ids or any(n.get('mesh') in ids and n.get('skin')!=si for n in data['nodes']):continue
            pp=[p['attrs'] for i in ids for p in data['meshes'][i]['parts']]
            if any('skinIndex' not in a for a in pp):continue
            used=np.unique(np.concatenate([read(a['skinIndex'])[read(a['skinWeight'])>0] for a in pp]))
            if not len(used) or len(used)>=len(skin['joints']):continue
            stats['jointsRemoved']+=len(skin['joints'])-len(used)
            lut=np.zeros(len(skin['joints']),np.uint32);lut[used]=np.arange(len(used))
            skin['joints']=[skin['joints'][i] for i in used]
            if 'inverseBindMatrices' in skin:skin['inverseBindMatrices']=add(read(skin['inverseBindMatrices'])[used])
            for a in pp:a['skinIndex']=add(lut[read(a['skinIndex'])],5121 if len(used)<256 else 5123)
    output=[]; lookup={}; packed={}
    def pack(i,usage=''):
        if (i,usage) in packed:return packed[i,usage]
        typ,w,norm,_=raw[i]
        a=read(i);meta={}
        if not faithful and settings.quantize and typ==5126 and len(a)>4:
            if usage=='position':
                lo=a.min(axis=0);span=a.max(axis=0)-lo
                meta['min']=lo.tolist();meta['step']=(span/65535).tolist()
                a=np.rint(np.clip((a-lo)/np.where(span==0,1,span),0,1)*65535)
                typ=5123
            elif usage in ('normal','tangent'):
                typ=5120 if mobile else 5122;norm=True
                a=np.rint(np.clip(a,-1,1)*(127 if mobile else 32767))
            elif usage in ('color','skinWeight','uv','uv1','uv2','uv3') and a.min()>=0 and a.max()<=1:
                typ=5121 if usage=='color' and mobile else 5123;norm=True
                a=np.rint(a*(255 if typ==5121 else 65535))
            if typ!=5126:stats['quantized']+=1
        if usage=='index' and typ==5125 and a.max()<65535 and not faithful:typ=5123
        meta["count"]=len(a)
        buf=np.ascontiguousarray(a,dtype=DT[typ]).tobytes()
        sig=(typ,w,norm,key(meta),buf)
        if sig not in lookup:
            if settings.compress and len(buf)>128:
                small=zlib.compress(buf,6)
                if len(small)+16<len(buf):buf=small;meta['zip']=True
            stats['compressedBytes']+=len(buf)
            lookup[sig]=len(output)
            output.append([typ,w,norm,base64.b64encode(buf).decode('ascii'),meta])
        packed[i,usage]=lookup[sig]
        return lookup[sig]
    for s in data['skins']:
        if 'inverseBindMatrices' in s:s['inverseBindMatrices']=pack(s['inverseBindMatrices'])
    for clip in data['clips']:
        for track in clip['tracks']:
            _,prop,x,y,mode=track
            t=read(x).reshape(-1);stats['keysBefore']+=len(t)
            if not faithful and settings.trim and mode=='LINEAR' and len(t)>2:
                vals=read(y).reshape(len(t),-1)
                if prop=='rotation':
                    keep=[0,len(t)-1] if np.all(vals==vals[0]) else None
                else:keep=reduce_track(t,vals,.0005 if mobile else .00005)
                if keep is not None and len(keep)<len(t):
                    x=add(t[keep,None]);y=add(vals[keep].reshape(-1,raw[y][1]))
            stats['keysAfter']+=len(read(x))
            track[2]=pack(x);track[3]=pack(y)
    table={};geom={}
    for mesh in data['meshes']:
        for p in mesh['parts']:
            a=p['attrs']
            if p['index'] is not None:
                idx=read(p['index']);p['index']=pack(p['index'],'index')
                if settings.lods and not faithful and not p['morphs'] and len(idx)>=144:
                    pos=read(a['position'])
                    joints=None
                    if 'skinIndex' in a:
                        joints=np.take_along_axis(read(a['skinIndex']),read(a['skinWeight']).argmax(axis=1)[:,None],axis=1)
                    last=idx;prev=p['index'];levels=[]
                    for grid in ((16,7) if mobile else (26,11)):
                        low=simplify(pos,idx,grid,joints)
                        if len(low)<len(last):
                            prev=pack(add(low,raw_id_type(low)),'index');last=low
                        levels.append(prev)
                    if levels[-1]!=p['index']:p['lod']=levels
            p['attrs']={k:pack(i,k) for k,i in a.items()}
            p['morphs']=[{k:pack(i) for k,i in m.items()} for m in p['morphs']]
            sig=key({k:v for k,v in p.items() if k!='material'})
            p['geo']=geom.setdefault(sig,len(geom))
    # Resolve each mesh signature only once, including heavily instanced scenes.
    seen=set()
    for mid,mesh in enumerate(data['meshes']):
        sig=key({k:v for k,v in mesh.items() if k!='name'})
        mesh['batch']=table.setdefault(sig,mid)
    for node in data['nodes']:
        if 'mesh' not in node:continue
        mesh=data['meshes'][node['mesh']]
        for p in mesh['parts']:
            stats['calls']+=1
            for level,i in enumerate([p['index']]+p.get('lod',[p['index']]*2)):
                orig=i if i is not None else p['attrs']['position']
                stats['triangles'][level]+=length(output[orig])//3
        if mesh['batch'] in seen:stats['duplicates']+=1
        seen.add(mesh['batch'])
    data.update(version=2,arrays=output,stats=stats,instance=settings.instances and not faithful,
                distances=[8,24] if mobile else [15,40])
    return data

def raw_id_type(indices):
    return 5123 if indices.max()<65535 else 5125

def length(item):
    return item[4]['count']
