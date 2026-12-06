// DennCad Quick 3D view. Driven from viewer3d_quick.py through `bridge`.
// Retained GPU scene: PBR materials, procedural sky as image-based light,
// soft sun shadows, SSAO, 4x MSAA and filmic tonemapping. Nothing is saved.
import QtQuick
import QtQuick3D
import QtQuick3D.Helpers

Item {
    id: root
    width: 1100
    height: 700
    property bool ortho: false
    property bool flat: false
    property var models: []
    // Model objects are reused across rebuilds (see rebuild()).
    property var modelPool: []
    // Spec string each cached material was built from.
    property var matSpecs: ({})
    property var mats: ({})
    property var texs: ({})
    property string hud: ""
    property int selUid: -999999
    property string selPart: ""
    property var hiMats: ({})
    // Materials dropped by a drawing switch stay referenced here so the
    // render thread never sees them garbage-collected mid-frame.
    property var retiredMats: []
    // 0=bare, 1=shadows, 2=IBL, 3=AO, 4=MSAA. Ramped from Python so the
    // first realize does not compile every effect in one GUI freeze.
    property int warmStage: 0

    View3D {
        id: view
        objectName: "view3d"
        anchors.fill: parent
        camera: root.ortho ? ocam : pcam
        renderMode: View3D.Offscreen

        environment: SceneEnvironment {
            id: env
            backgroundMode: (root.flat || root.warmStage < 2) ? SceneEnvironment.Color : SceneEnvironment.SkyBox
            clearColor: "#f7f5f0"
            // Sky gradient generated (and cached) in viewer3d_quick.sky_rgba.
            lightProbe: Texture { id: skyTex; textureData: root.warmStage >= 2 ? bridge.skyTexture() : null }
            probeExposure: 0.9

            antialiasingMode: root.warmStage >= 4 ? SceneEnvironment.MSAA : SceneEnvironment.NoAA
            antialiasingQuality: SceneEnvironment.High
            specularAAEnabled: root.warmStage >= 4
            aoEnabled: root.warmStage >= 3 && !root.flat
            aoStrength: 90
            aoDistance: 32
            aoSoftness: 30
            aoSampleRate: 3
            aoDither: true
            tonemapMode: SceneEnvironment.TonemapModeFilmic
        }

        PerspectiveCamera {
            id: pcam
            fieldOfView: 40
            clipNear: 2
            clipFar: 100000
        }
        OrthographicCamera {
            id: ocam
            clipNear: 2
            clipFar: 100000
        }

        DirectionalLight {
            id: sun
            color: "#fff4e2"
            brightness: 1.65
            castsShadow: root.warmStage >= 1
            shadowMapQuality: Light.ShadowMapQualityHigh
            softShadowQuality: Light.PCF4
            pcfFactor: 2.5
            shadowFactor: 78
            shadowBias: 8
            shadowMapFar: 8000
            ambientColor: "#3a4a5c"
        }

        Node { id: sceneRoot }

        // One large ground plane under the building (replaces the lot square).
        Texture { id: gAlb; tilingModeHorizontal: Texture.Repeat; tilingModeVertical: Texture.Repeat
                  generateMipmaps: true; mipFilter: Texture.Linear }
        Texture { id: gNrm; tilingModeHorizontal: Texture.Repeat; tilingModeVertical: Texture.Repeat
                  generateMipmaps: true; mipFilter: Texture.Linear }
        Texture { id: gRgh; tilingModeHorizontal: Texture.Repeat; tilingModeVertical: Texture.Repeat
                  generateMipmaps: true; mipFilter: Texture.Linear }
        Texture { id: gFade; textureData: bridge ? bridge.texture("groundfade", "alpha") : null }
        Model {
            id: groundModel
            objectName: "ground"
            property int uid: -1
            property string part: "ground"
            property string matKey: "ground"
            visible: false
            source: "#Rectangle"
            eulerRotation.x: -90
            castsShadows: false
            receivesShadows: true
            pickable: true
            materials: PrincipledMaterial {
                id: gMat; baseColor: "#5a6b44"; roughness: 0.95; specularAmount: 0.2
                // Radial fade at the edge; the sky's horizon haze shows through.
                opacityMap: gFade
                opacityChannel: Material.A
                alphaMode: PrincipledMaterial.Blend
            }
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: hudText.implicitHeight + 8
        color: "#80101820"
        visible: root.hud.length > 0
        Text {
            id: hudText
            anchors.verticalCenter: parent.verticalCenter
            x: 8
            color: "#dbe8f5"
            font.pixelSize: 11
            text: root.hud
        }
    }

    Component { id: modelComp
        Model {
            property int uid: -1
            property string part: ""
            property string matKey: ""
            pickable: true
            castsShadows: matKey !== "glass"
            receivesShadows: true
        }
    }
    Component { id: matComp
        PrincipledMaterial { }
    }
    Component { id: texComp
        Texture {
            tilingModeHorizontal: Texture.Repeat
            tilingModeVertical: Texture.Repeat
            generateMipmaps: true
            mipFilter: Texture.Linear
            minFilter: Texture.Linear
            magFilter: Texture.Linear
        }
    }

    function texture(name, kind) {
        var k = name + "|" + kind
        if (texs[k])
            return texs[k]
        var t = texComp.createObject(sceneRoot, { textureData: bridge.texture(name, kind) })
        texs[k] = t
        return t
    }

    function material(key) {
        if (mats[key])
            return mats[key]
        var s = bridge.materialSpec(key)
        matSpecs[key] = JSON.stringify(s)
        var m = matComp.createObject(sceneRoot, {
            baseColor: s.base,
            roughness: s.roughness,
            metalness: s.metalness,
            opacity: s.opacity,
            specularAmount: s.specular,
            clearcoatAmount: s.clearcoat
        })
        if (s.blend)
            m.alphaMode = PrincipledMaterial.Blend
        if (s.albedo !== "")
            m.baseColorMap = texture(s.albedo, "albedo")
        if (s.normal !== "") {
            m.normalMap = texture(s.normal, "normal")
            m.normalStrength = s.normalStrength
        }
        if (s.roughnessMap !== "")
            m.roughnessMap = texture(s.roughnessMap, "roughness")
        if (s.transmission > 0) {
            m.transmissionFactor = s.transmission
            m.indexOfRefraction = s.ior
            m.thicknessFactor = s.thickness
        }
        if (s.emissiveR || s.emissiveG || s.emissiveB)
            m.emissiveFactor = Qt.vector3d(s.emissiveR, s.emissiveG, s.emissiveB)
        mats[key] = m
        return m
    }

    function highlight(key) {
        if (hiMats[key])
            return hiMats[key]
        var base = material(key)
        var h = matComp.createObject(sceneRoot, {
            baseColor: base.baseColor, roughness: base.roughness,
            metalness: base.metalness, opacity: base.opacity,
            baseColorMap: base.baseColorMap, normalMap: base.normalMap,
            roughnessMap: base.roughnessMap,
            normalStrength: base.normalStrength,
            transmissionFactor: base.transmissionFactor,
            indexOfRefraction: base.indexOfRefraction,
            thicknessFactor: base.thicknessFactor,
            emissiveFactor: Qt.vector3d(0.10, 0.22, 0.30)
        })
        hiMats[key] = h
        return h
    }

    function isSelected(m) {
        return m.uid === selUid && (selUid !== -1 || m.part === selPart)
    }

    function applySelection() {
        for (var i = 0; i < models.length; ++i) {
            var m = models[i]
            m.materials = [isSelected(m) ? highlight(m.matKey) : material(m.matKey)]
        }
    }

    function rebuild() {
        // Reuse Model objects: creating and destroying a few hundred per open
        // grew the process by several MB each time.
        var pool = modelPool
        var n = bridge.meshCount()
        for (var j = 0; j < n; ++j) {
            var info = bridge.meshInfo(j)
            var m
            if (j < pool.length) {
                m = pool[j]
                m.geometry = bridge.meshGeometry(j)
                m.uid = info.uid
                m.part = info.part
                m.matKey = info.material
                m.objectName = info.part + ":" + info.uid
                m.visible = !info.pickOnly
                m.pickable = !info.pickOnly
            } else {
                m = modelComp.createObject(sceneRoot, {
                    geometry: bridge.meshGeometry(j),
                    uid: info.uid,
                    part: info.part,
                    matKey: info.material,
                    objectName: info.part + ":" + info.uid,
                    visible: !info.pickOnly,
                    pickable: !info.pickOnly
                })
                pool.push(m)
            }
            m.materials = [isSelected(m) ? highlight(info.material) : material(info.material)]
        }
        for (var k = n; k < pool.length; ++k) {
            // Hide only. Clearing geometry or materials here can free GPU
            // objects while a frame is still in flight (hard crash on a
            // drawing switch after resize / orbit).
            pool[k].visible = false
            pool[k].pickable = false
        }
        modelPool = pool
        models = pool.slice(0, n)
    }

    Connections {
        target: bridge
        function onSceneReady() {
            // Keep materials whose spec did not change; rebuild the rest.
            var oldM = root.mats, oldH = root.hiMats, keepM = ({}), keepH = ({}), dropM = [], dropH = []
            for (var k in oldM) {
                if (JSON.stringify(bridge.materialSpec(k)) === root.matSpecs[k]) {
                    keepM[k] = oldM[k]
                    if (oldH[k]) keepH[k] = oldH[k]
                } else {
                    dropM.push(oldM[k])
                    if (oldH[k]) dropH.push(oldH[k])
                }
            }
            for (var h in oldH) if (!keepH[h] && dropH.indexOf(oldH[h]) < 0) dropH.push(oldH[h])
            root.mats = keepM
            root.hiMats = keepH
            root.rebuild()
            var g = bridge.groundInfo()
            groundModel.visible = g.visible
            if (g.visible) {
                groundModel.position = Qt.vector3d(g.cx, g.y, g.cz)
                groundModel.scale = Qt.vector3d(g.size / 100, g.size / 100, 1)
                var s = bridge.materialSpec(g.key)
                var rep = g.size / g.tile
                gMat.baseColor = s.base
                gMat.roughness = s.roughness
                gMat.specularAmount = s.specular
                gAlb.scaleU = rep; gAlb.scaleV = rep; gNrm.scaleU = rep; gNrm.scaleV = rep
                gRgh.scaleU = rep; gRgh.scaleV = rep
                if (s.albedo !== "") { gAlb.textureData = bridge.texture(s.albedo, "albedo"); gMat.baseColorMap = gAlb }
                else gMat.baseColorMap = null
                if (s.normal !== "") { gNrm.textureData = bridge.texture(s.normal, "normal"); gMat.normalMap = gNrm; gMat.normalStrength = s.normalStrength }
                else gMat.normalMap = null
                if (s.roughnessMap !== "") { gRgh.textureData = bridge.texture(s.roughnessMap, "roughness"); gMat.roughnessMap = gRgh }
                else gMat.roughnessMap = null
            }
            // Keep retired materials alive as children of sceneRoot.
            // destroy() while the render thread still holds them is the
            // hard-exit seen on a kept-dialog drawing switch.
            if (!root.retiredMats)
                root.retiredMats = []
            for (var a = 0; a < dropM.length; ++a) root.retiredMats.push(dropM[a])
            for (var b = 0; b < dropH.length; ++b) root.retiredMats.push(dropH[b])
        }
        function onSelectionChanged(uid, part) { root.selUid = uid; root.selPart = part; root.applySelection() }
        function onCameraChanged(c) {
            root.ortho = c.ortho
            var cam = c.ortho ? ocam : pcam
            cam.clipNear = c.near
            cam.clipFar = c.far
            if (c.ortho) {
                ocam.horizontalMagnification = c.mag
                ocam.verticalMagnification = c.mag
            } else {
                pcam.fieldOfView = c.fov
            }
            cam.position = Qt.vector3d(c.ex, c.ey, c.ez)
            cam.lookAt(Qt.vector3d(c.tx, c.ty, c.tz))
        }
        function onLookChanged(l) {
            root.flat = l.flat
            root.hud = l.hud
            env.aoEnabled = l.ao
            env.probeExposure = l.probe
            sun.brightness = l.sunBright
            if (l.sunAmbient)
                sun.ambientColor = l.sunAmbient
            var r = Math.max(200, l.radius)
            sun.shadowMapFar = Math.min(r * 6, 8000)
            sun.position = Qt.vector3d(l.cx + l.sx * r * 3, l.cy + l.sy * r * 3, l.cz + l.sz * r * 3)
            sun.eulerRotation = Qt.vector3d(l.sunPitch, l.sunYaw, 0)
        }
        function onPickRequested(x, y) {
            var r = view.pick(x, y)
            var o = r.objectHit
            if (o && o.uid !== undefined)
                bridge.reportPick(o.uid, o.part, o.matKey, r.scenePosition.x,
                                  r.scenePosition.y, r.scenePosition.z, true)
            else
                bridge.reportPick(-1, "", "", 0, 0, 0, false)
        }
    }
}
