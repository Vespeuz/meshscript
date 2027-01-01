# MeshScript 2.0 for Three.js

[Open the viewer](https://vespeuz.github.io/meshscript/) · [Blender 2.0 add-on ZIP](https://vespeuz.github.io/meshscript/MeshScript-2.0.0.zip) · [Shared JavaScript runtime](addon/runtime.mjs) · [Previous 1.0 ZIP](docs/MeshScript-1.0.0.zip)

Export Blender artwork as a JavaScript module or JSON. The viewer reads both version 1 and 2 files locally. Select **100 props** and switch **Batch repeated props** off and on to compare actual rendering calls. Use the detail buttons on **Pip robot** to inspect geometry at each level.

## Artist workflow

1. In Blender, open **Edit → Preferences → Add-ons → Install from Disk** and choose the 2.0 ZIP intact. Enable MeshScript and the bundled glTF exporter.
2. In Object Mode select the meshes, rig, and attachments. Press **N** in the 3D Viewport. Under **MeshScript**, click **Analyze selected meshes** for evaluated triangle counts, linked copies, estimated draw calls, and texture memory. The audit counts directly linked image nodes and assumes RGBA8 with mipmaps. It does not measure actual GPU allocation.
3. Use **File → Export → MeshScript for Three.js**. Choose JavaScript module for a portable asset or JSON for multiple assets using the shared runtime. Version 2 JSON needs the version 2 runtime. Update your runtime before switching exports.
4. Choose a target and enable optional features as needed. For a rig, keep the armature selected, use four normalized weights per vertex, and disable Apply modifiers when exporting shape keys. Bake node-based procedural shaders to images. Review custom properties before exporting them.
5. Drop the result on the viewer. Check the full silhouette, animations and distant views. Measure performance inside the actual game before shipping.

| Target | Position storage | Normals | Image limit when resizing | Optional LOD switches |
|---|---|---|---|---|
| Mobile | 16-bit per axis per part | 8-bit | 1024 px | 8 and 24 scene units |
| Desktop | 16-bit per axis per part | 16-bit | 2048 px | 15 and 40 scene units |
| Full precision | Original | Original | Original | Disabled |

Desktop is the default. Full precision keeps the interchange data at original precision with optional lossless compression. The Blender conversion itself still triangulates and samples animations.

### What each optimization does

- **Compress buffers** uses DEFLATE when it shrinks a payload. Browser loading uses DecompressionStream. Turn it off for older browsers. Quantization expands positions to floats at load time while compatible normals, weights, colors and UVs remain normalized integers.
- **LOD indices** add alternate index buffers over the same vertices. This can increase file size. The simplifier clusters nearby vertices, protects boundaries and separates dominant joints. It skips morph targets and small parts. Check thin geometry and deforming joints for artifacts. Some meshes retain full detail. Distances use the object or batch center.
- **Batch static copies** groups matching opaque leaf nodes under the same parent in 32-unit spatial cells. Animated, skinned, mirrored, morphing or custom-property nodes stay separate. Individual batched transforms become instance matrices. Avoid batching props that require independent scene nodes. Use batch.userData.sourceNames for instance names.
- **Merge equivalent materials** ignores names and combines compatible primitives. The first material name wins. Leave it off for separately customizable finishes.
- **Atlas compatible base maps** requires material merging. It packs small opaque UV0 base maps with matching shader settings and 8-pixel gutters. Repeating UVs, normal maps, additional PBR maps, morphs and transformed UVs are skipped. The atlas rewrites UVs. Inspect mipmaps at long distances.
- **WebP** is optional and lossy. Avoid it for precise data maps. Resized and atlased images use PNG. Smaller encoded textures reduce transfer cost. Resizing reduces the decoded pixel count. No GPU block compression is applied.
- **Compact skin palettes** removes unweighted joint entries while retaining the bone hierarchy. **Reduce animation keys** preserves linear samples within a per-component tolerance of 0.00005 for desktop or 0.0005 for mobile. Only constant rotations are reduced.
- Geometry and textures are shared across repeated calls using the same asset object and Three.js namespace. Materials, bones and animation clips remain independent. Use the share option below to isolate editable geometry.

## Game integration

~~~js
import * as THREE from 'three';
import createModel, { updateLOD, disposeModel } from './Character.mjs';

const avatar = await createModel(THREE, {
  share: true,
  distances: [12, 35],
  onMaterial(m) {
    if (m.name === 'Team cloth') m.color.set('#17609c');
  }
});
scene.add(avatar);
const mixer = new THREE.AnimationMixer(avatar);
if (avatar.animations.length) mixer.clipAction(avatar.animations[0]).play();

function update(deltaSeconds) {
  mixer.update(deltaSeconds);
  updateLOD(avatar, camera);
}

function removeAvatar() {
  mixer.stopAllAction();
  mixer.uncacheRoot(avatar);
  scene.remove(avatar);
  disposeModel(avatar);
}
~~~

Import only trusted modules. Call update before rendering with the current camera. Pass 0, 1 or 2 as the third argument to updateLOD to force detail. Use the disposal and LOD functions from the same module that built the model. Call disposeModel for each instance after removing it. The last disposal releases shared geometry and textures. Do not dispose shared resources manually.

For JSON, copy [runtime.mjs](addon/runtime.mjs) into the project. Reuse the parsed object for pooling.

~~~js
import { buildModel, updateLOD, disposeModel } from './runtime.mjs';
const data = await (await fetch('./Props.json')).json();
const props = await buildModel(THREE, data, { instances: true, cellSize: 32 });
scene.add(props);
~~~

## Reproducible examples

| Check | Baseline | Optimized |
|---|---:|---:|
| Pip JSON, same rig and timeline | 1,038,250 bytes in v1 | 283,319 bytes in mobile v2 with LOD |
| Pip triangles | 20,448 full | 10,840 mid · 7,436 low |
| Pip animation keys | 501 | 375 |
| 100 identical spheres in one cell | 100 draws | 1 instanced draw |

These are sample-specific measurements. The inspector counts visible draws and triangles for a single color pass, excluding the grid, skeleton helper and ground shadow. Other game passes can increase costs. No frame-rate improvement is implied.

## Build and test

Use Node 22 or newer. Run **npm install**, **npm test**, then **npm run build**. GitHub Pages serves docs. Build the Blender extension with **blender --command extension build --source-dir addon --output-filepath docs/MeshScript-2.0.0.zip**. Tested in Blender 5.2.0 and Chrome with Three.js r180. Blender 4.5 is declared as the minimum but has not been verified.

The extension temporarily uses Blender's glTF conversion. Games need neither GLB files nor GLTFLoader. Blender-specific shader graphs, physics and scripts are outside the runtime.

The Blender extension uses [GPL-3.0-or-later](addon/LICENSE.txt). The game runtime contains its MIT notice. The bundled viewer includes Three.js and its MIT notice.
