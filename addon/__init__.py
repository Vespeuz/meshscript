# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory, NamedTemporaryFile
import traceback
import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty, IntProperty
from bpy_extras.io_utils import ExportHelper
from .convert import convert

def export_asset(context, dest, settings):
    scene = context.scene
    frame, sub = scene.frame_current, scene.frame_subframe
    dest = Path(dest)
    if settings.scope == 'SELECTED' and not context.selected_objects:
        raise ValueError("Select the meshes and their armature first")
    if settings.modifiers and any(
        o.type=='MESH' and o.data.shape_keys for o in context.view_layer.objects
        if (o.select_get() if settings.scope=='SELECTED' else o.visible_get())
    ):
        raise ValueError("Disable Apply Modifiers to preserve shape keys")
    with TemporaryDirectory(prefix="meshscript_") as directory:
        path = Path(directory)/'asset.gltf'
        params = dict(filepath=str(path),check_existing=False,export_format='GLTF_SEPARATE',
            use_selection=settings.scope=='SELECTED',use_visible=settings.scope=='VISIBLE',
            use_active_scene=True,export_texcoords=True,export_normals=True,
            export_tangents=settings.tangents,export_yup=True,export_skins=True,
            export_morph=True,export_morph_normal=True,export_all_influences=False,
            export_influence_nb=4,export_animations=settings.animations,export_force_sampling=True,
            export_anim_slide_to_zero=True,export_frame_step=settings.step,export_animation_mode=settings.clips,
            export_extras=settings.custom_props,export_apply=settings.modifiers,
            export_materials='EXPORT',export_image_format='AUTO' if settings.textures else 'NONE',
            export_vertex_color=settings.colors,export_keep_originals=False,export_cameras=False,
            export_lights=False,export_draco_mesh_compression_enable=False,
            export_meshopt_compression_enable=False,export_gpu_instances=False)
        try:
            props=bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
        except Exception as exc:
            raise RuntimeError("Enable Blender's bundled glTF 2.0 add-on first") from exc
        try:
            result=bpy.ops.export_scene.gltf(**{k:v for k,v in params.items() if k in props})
            if 'FINISHED' not in result or not path.exists():
                raise RuntimeError("Blender could not convert the selection. Check the system console")
            data=convert(path)
        finally:
            if scene.frame_current!=frame or scene.frame_subframe!=sub:
                scene.frame_set(frame,subframe=sub)
    data['name']=dest.stem
    output=json.dumps(data,ensure_ascii=True,separators=(',',':'),allow_nan=False).replace('<',r'\u003c')
    if settings.bundle=='MODULE':
        runtime=Path(__file__).with_name('runtime.mjs').read_text(encoding='utf8')
        output=(runtime+'\nconst asset='+output+';\n'
                'export const createModel=(THREE,options)=>buildModel(THREE,asset,options);\n'
                'export default createModel;\n')
    tmp=None
    try:
        with NamedTemporaryFile(mode='w',encoding='utf8',dir=dest.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write(output)
        os.replace(tmp,dest)
    finally:
        if tmp and tmp.exists():
            tmp.unlink()
    return data

class MESHSCRIPT_OT_export(bpy.types.Operator,ExportHelper):
    bl_idname="export_scene.meshscript"
    bl_label="Export MeshScript"
    bl_description="Create a portable JavaScript asset for Three.js"
    bl_options={'PRESET'}
    @property
    def filename_ext(self):
        return '.mjs' if self.bundle=='MODULE' else '.json'
    filter_glob:StringProperty(default='*.mjs;*.json',options={'HIDDEN'})
    bundle:EnumProperty(name="Output",items=[
        ('MODULE','JavaScript module (.mjs)','Self-contained asset with an async createModel function'),
        ('DATA','Data only (.json)','Load using buildModel from the shared runtime.mjs')])
    scope:EnumProperty(name="Include",items=[
        ('SELECTED','Selection','Include the selected meshes, armatures and attachments'),
        ('VISIBLE','Visible scene','Include all visible objects in this scene')])
    textures:BoolProperty(name="Embed images",default=True,description="Pack supported images as data URLs")
    colors:EnumProperty(name="Vertex colors",items=[
        ('MATERIAL','Used by material','Follow the material node connections'),
        ('ACTIVE','Active layer','Multiply the base color by the active color attribute'),
        ('NONE','None','Skip color attributes')])
    modifiers:BoolProperty(name="Apply modifiers",default=False,description="Evaluate mesh modifiers. Keep off for shape keys")
    tangents:BoolProperty(name="Tangents",default=False,description="Include tangents for UV-mapped surfaces with normal maps")
    custom_props:BoolProperty(name="Custom properties",default=False,description="Include object extras in userData. Review before sharing")
    animations:BoolProperty(name="Animation clips",default=True)
    clips:EnumProperty(name="Source",items=[
        ('ACTIONS','Actions','Export compatible actions as clips'),
        ('NLA_TRACKS','NLA tracks','Group animation by NLA track name'),
        ('SCENE','Timeline','Bake the current scene timeline')])
    step:IntProperty(name="Frame step",default=1,min=1,max=120)

    @classmethod
    def poll(cls,context):
        return context.mode=='OBJECT'

    def check(self,context):
        p=Path(self.filepath)
        if not p.name:
            return False
        if p.suffix.lower() in {'.json','.mjs'} and p.suffix!=self.filename_ext:
            self.filepath=str(p.with_suffix(self.filename_ext))
            return True
        return super().check(context)

    def draw(self,context):
        layout=self.layout
        layout.prop(self,'bundle')
        layout.prop(self,'scope')
        if self.bundle=='DATA':
            layout.label(text="Requires runtime.mjs in your game",icon='INFO')
        box=layout.box()
        box.label(text='Geometry and materials',icon='MESH_DATA')
        for k in ('textures','colors','modifiers','tangents','custom_props'):
            box.prop(self,k)
        if self.modifiers:
            box.label(text="Incompatible with shape keys",icon='ERROR')
        box=layout.box()
        box.prop(self,'animations')
        col=box.column()
        col.active=self.animations
        col.prop(self,'clips')
        col.prop(self,'step')
        layout.label(text="Select the rig with its meshes",icon='ARMATURE_DATA')
        layout.label(text="Bake procedural shaders to images",icon='IMAGE_DATA')

    def execute(self,context):
        try:
            dest=Path(bpy.path.abspath(self.filepath))
            if dest.suffix.lower()!=self.filename_ext:
                raise ValueError("Choose a filename ending in "+self.filename_ext)
            data=export_asset(context,dest,self)
            if data['warnings']:
                self.report({'WARNING'},"Some extensions use fallback values: "+', '.join(data['warnings']))
            self.report({'INFO'},f"MeshScript: {len(data['meshes'])} meshes, {len(data['skins'])} skins, {len(data['clips'])} clips, {dest.stat().st_size/1048576:.2f} MiB")
            return {'FINISHED'}
        except Exception as e:
            traceback.print_exc()
            self.report({'ERROR'},str(e)[:320])
            return {'CANCELLED'}

def menu(self,context):
    self.layout.operator(MESHSCRIPT_OT_export.bl_idname,text="MeshScript for Three.js (.mjs / .json)")

def register():
    bpy.utils.register_class(MESHSCRIPT_OT_export)
    bpy.types.TOPBAR_MT_file_export.append(menu)

def unregister():
    bpy.types.TOPBAR_MT_file_export.remove(menu)
    bpy.utils.unregister_class(MESHSCRIPT_OT_export)

