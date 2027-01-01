# MeshScript for Three.js

Export Blender models as standalone JavaScript modules or JSON data. Inspect the results in your browser with an animated sample robot, clip controls, skeleton overlays and wireframe rendering.

[Open the viewer](https://vespeuz.github.io/meshscript/) · [Download the Blender extension](https://github.com/Vespeuz/meshscript/raw/refs/heads/main/docs/MeshScript-1.0.0.zip) · [Offline viewer](https://github.com/Vespeuz/meshscript/raw/refs/heads/main/docs/index.html)

## Export a model

1. In Blender, open **Edit → Preferences → Add-ons → Install from Disk** and select the extension ZIP without extracting it.
2. Enable MeshScript and Blender's bundled glTF exporter. In Object Mode, select the meshes and their armature.
3. Choose **File → Export → MeshScript for Three.js**. Select JavaScript module for a standalone asset or JSON for a shared runtime.
4. Drop the export onto the viewer. It reads the embedded data locally without executing the imported module.

## Load a trusted module

```js
import * as THREE from 'three';
import createModel from './Character.mjs';

const model = await createModel(THREE);
scene.add(model);
const mixer = new THREE.AnimationMixer(model);
if (model.animations.length) mixer.clipAction(model.animations[0]).play();
// Call mixer.update(deltaSeconds) in your render loop.
```

For JSON exports, copy [runtime.mjs](addon/runtime.mjs) into your project and call `await buildModel(THREE, data)`. The exporter uses temporary glTF data inside Blender. No GLB or GLTFLoader is required at runtime. Bake procedural shaders to images first. Use up to four bone influences per vertex and disable Apply Modifiers for shape keys.

## Build

Run `npm install` and `npm run build` from this directory. GitHub Pages serves the docs folder. Build the extension with `blender --command extension build --source-dir addon --output-filepath docs/MeshScript-1.0.0.zip`. Tested with Blender 5.2 and Three.js r180.

## Licenses

The Blender extension uses [GPL-3.0-or-later](addon/LICENSE.txt). The JavaScript runtime includes its MIT notice. The bundled viewer includes Three.js and its MIT notice.
