# DennGL asset licences (CP, cp-rend-look)

Every texture and HDRI under `assets/pbr/` and `assets/hdri/` is **CC0 1.0 Universal** (public domain dedication):
no attribution is required, commercial closed-source use is allowed. Provenance is kept anyway: source page,
download URL, licence and SHA-256 of every shipped file. Downloaded 2026-11-30 by Code Prince (dev box);
the app itself never downloads anything (no network calls).

- ambientCG licence: https://docs.ambientcg.com/license/ (CC0 1.0)
- Poly Haven licence: https://polyhaven.com/license (CC0 1.0)
- CC0 text: https://creativecommons.org/publicdomain/zero/1.0/

Edits: some maps were resized 2048 -> 1024 with Lanczos and re-saved as JPEG q90 (listed per set); 
unused maps (NormalDX, previews, .blend/.mtlx, and the non-metal Metalness of WoodSiding008) were not shipped.

## Procedural materials (no texture files)

- `proc:asphalt3tab` - asphalt 3-tab shingles (task 7.2), `shaders/material.glsl` proc_asphalt; own code, no texture files.
- `proc:vinyl_lap` - vinyl lap siding (CP r9): flat satin colour, courses / butt shadow from `pbr.frag` u_lap; own code,
  no texture files (replaces WoodSiding008 on lap siding: no wood grain, nails or panel seams). WoodSiding008 stays on
  shake / batten siding.
- `proc:horizon_ring` - distant tree lines / low ridge at the horizon (CP r10): `shaders/horizon.glsl` (sky pass), hashed
  silhouettes lit by the sky + sun and hazed by distance; own code, no texture files, no reference images.
- `proc:framing` - framing members (CP r12, CQ's member hook): `denngl_passes/framing_mat.py` tags (tji_flange, tji_web, osb_rim, lvl,
  lumber / fir / spf, pt / pt_incised) -> `shaders/material.glsl` proc_framing (u_proc 3, u_frame): sawn SPF / fir with
  growth rings, fibres, knots and a per-piece colour (seed on the binormal, crc32 of the member id), LVL veneer layers and
  glue lines on cut ends / edges, OSB oriented strands with a plain ink stencil (outlined box, bars and dots only: no text,
  logos, brand names or grade marks), pressure-treated green with uneven take-up and optional incising; member-axis uv in
  inches (no stretching), end grain on the cut faces.  Own code, no texture files, no reference images.

## PBR sets (ambientCG)

### Bricks076C (2K) - brick veneer (running bond)
- Source: https://ambientcg.com/view?id=Bricks076C
- Download: https://ambientcg.com/get?file=Bricks076C_2K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 40 in
- Resized: Bricks076C_2K-JPG_AmbientOcclusion.jpg 2048->1024 (q90); Bricks076C_2K-JPG_Displacement.jpg 2048->1024 (q90); Bricks076C_2K-JPG_Roughness.jpg 2048->1024 (q90)

| File | Bytes | SHA-256 |
|---|---:|---|
| `Bricks076C/Bricks076C_2K-JPG_AmbientOcclusion.jpg` | 360,309 | `795d2ad49e49360eabdbe45777a2da9be662a8063e13f321adf349c408d979fb` |
| `Bricks076C/Bricks076C_2K-JPG_Color.jpg` | 5,620,767 | `df59759bee194f321e8c36136a50a31bb32fc8bf69776e4c2b3842a70d6b7690` |
| `Bricks076C/Bricks076C_2K-JPG_Displacement.jpg` | 163,417 | `ae98289982b5e4febb20db3236dfc07ad8e7ed096420443c17ee44dd19dc4a00` |
| `Bricks076C/Bricks076C_2K-JPG_NormalGL.jpg` | 8,526,002 | `adfd8e89d9fcdb5b53bf29f94f6aca96cf9ead58ac24ccab823e07bf139ef39f` |
| `Bricks076C/Bricks076C_2K-JPG_Roughness.jpg` | 270,785 | `3ea3e7c35784dd0f9ed7d445676c4fb21b4d55088651e569418f8eba7aca9ecd` |

### Chipboard005 (2K) - OSB sheathing
- Source: https://ambientcg.com/view?id=Chipboard005
- Download: https://ambientcg.com/get?file=Chipboard005_2K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 36 in
- Resized: Chipboard005_2K-JPG_Color.jpg 2048->1024 (q90); Chipboard005_2K-JPG_Displacement.jpg 2048->1024 (q90); Chipboard005_2K-JPG_NormalGL.jpg 2048->1024 (q90); Chipboard005_2K-JPG_Roughness.jpg 2048->1024 (q90)

| File | Bytes | SHA-256 |
|---|---:|---|
| `Chipboard005/Chipboard005_2K-JPG_Color.jpg` | 287,204 | `1f5f7b56f3deb4342717e01439e9e97d06c548e7da040aa68215e9b652e4454f` |
| `Chipboard005/Chipboard005_2K-JPG_Displacement.jpg` | 311,926 | `e076e63384d41f5bd7389f0ec7c4631cde852dad79ea4ca3c71317703a2e171c` |
| `Chipboard005/Chipboard005_2K-JPG_NormalGL.jpg` | 299,120 | `8d431f4474b5d07a440b29214fb151b7794ad194f573074383ebc81b96f733a8` |
| `Chipboard005/Chipboard005_2K-JPG_Roughness.jpg` | 252,273 | `57f2ed8d8a7d98cf381fbb194834556359b95ae60bed4f298a1213c0eeaf961f` |

### Concrete034 (2K) - concrete foundation / slab / flatwork
- Source: https://ambientcg.com/view?id=Concrete034
- Download: https://ambientcg.com/get?file=Concrete034_2K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 80 in
- Resized: Concrete034_2K-JPG_Displacement.jpg 2048->1024 (q90); Concrete034_2K-JPG_Roughness.jpg 2048->1024 (q90)

| File | Bytes | SHA-256 |
|---|---:|---|
| `Concrete034/Concrete034_2K-JPG_Color.jpg` | 1,156,573 | `fa27982687596d7aa080db1e9b88c30f48a3c32eb3e50b27a2ea27c431e4cde9` |
| `Concrete034/Concrete034_2K-JPG_Displacement.jpg` | 109,598 | `5863390bb1c1a910caa9cb01cd95ff62b5e16fc28f84caf5761473985cd5c204` |
| `Concrete034/Concrete034_2K-JPG_NormalGL.jpg` | 3,325,261 | `b077dfe6b3b8fbe794d82b9014d030fa01984a25ab67d2e21310995e6ea5b881` |
| `Concrete034/Concrete034_2K-JPG_Roughness.jpg` | 136,808 | `5ab20159001281300f50a62aa33bc8f293ee7a603ac3c9f8d7094bd0ba40f31b` |

### CorrugatedSteel007A (2K) - metal roofing and metal wall panels
- Source: https://ambientcg.com/view?id=CorrugatedSteel007A
- Download: https://ambientcg.com/get?file=CorrugatedSteel007A_2K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 48 in
- Resized: CorrugatedSteel007A_2K-JPG_AmbientOcclusion.jpg 2048->1024 (q90); CorrugatedSteel007A_2K-JPG_Displacement.jpg 2048->1024 (q90); CorrugatedSteel007A_2K-JPG_Metalness.jpg 2048->1024 (q90); CorrugatedSteel007A_2K-JPG_Roughness.jpg 2048->1024 (q90)

| File | Bytes | SHA-256 |
|---|---:|---|
| `CorrugatedSteel007A/CorrugatedSteel007A_2K-JPG_AmbientOcclusion.jpg` | 68,646 | `37513c9045dfa8f3190cd93c46dc03b4bcb1eef05e011288d3cdc54450a15a1a` |
| `CorrugatedSteel007A/CorrugatedSteel007A_2K-JPG_Color.jpg` | 689,208 | `f7474cf7d802e0c8555eedc86b4c64443cf4a5306605c5ff8b8bc9fba29d8142` |
| `CorrugatedSteel007A/CorrugatedSteel007A_2K-JPG_Displacement.jpg` | 70,915 | `063d1a1606fdbe895ec5176a6e78389b92de8e1a3863e42af8a2c0d6ff80aac9` |
| `CorrugatedSteel007A/CorrugatedSteel007A_2K-JPG_Metalness.jpg` | 18,879 | `8002dc2e2cdcad21d8930026ef46648256751beb2ba1a29e6ab64fe7cb7334a9` |
| `CorrugatedSteel007A/CorrugatedSteel007A_2K-JPG_NormalGL.jpg` | 6,072,370 | `20765cbbb31ee9e65486521f4ba9f04f405fd81e0055468d4dabd290223fd39f` |
| `CorrugatedSteel007A/CorrugatedSteel007A_2K-JPG_Roughness.jpg` | 134,087 | `f76601f1d8827c5f40531eee4fe23af03727017288d66ea3748ca5c69369b7b6` |

### Grass004 (2K) - lawn ground under the grass blades
- Source: https://ambientcg.com/view?id=Grass004
- Download: https://ambientcg.com/get?file=Grass004_2K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 60 in
- Resized: Grass004_2K-JPG_AmbientOcclusion.jpg 2048->1024 (q90); Grass004_2K-JPG_Color.jpg 2048->1024 (q90); Grass004_2K-JPG_Displacement.jpg 2048->1024 (q90); Grass004_2K-JPG_NormalGL.jpg 2048->1024 (q90); Grass004_2K-JPG_Roughness.jpg 2048->1024 (q90)

| File | Bytes | SHA-256 |
|---|---:|---|
| `Grass004/Grass004_2K-JPG_AmbientOcclusion.jpg` | 554,733 | `a529ac956928e424741cc2002e7bbebdcdd4fa6881946c1dc4cf8e7af7b3c851` |
| `Grass004/Grass004_2K-JPG_Color.jpg` | 521,385 | `f26a326ae2f83d01b091fc3a9751a10ab242c87854fd68926b1f852030c53222` |
| `Grass004/Grass004_2K-JPG_Displacement.jpg` | 564,387 | `8e9ce3953ab4be4abdb98ead3a0ea4bae9c4f8e70a156d28036bd9f97c970eb1` |
| `Grass004/Grass004_2K-JPG_NormalGL.jpg` | 620,071 | `0f6188e3e460eb74497f7ae9a81e2c4edea01f51efb1a0e84369785d67131a7b` |
| `Grass004/Grass004_2K-JPG_Roughness.jpg` | 498,303 | `fd9c78efb162170f089210149c7749b592e91902f1676f01d2600182049e732a` |

### Ground037 (1K) - soil / dirt
- Source: https://ambientcg.com/view?id=Ground037
- Download: https://ambientcg.com/get?file=Ground037_1K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 60 in

| File | Bytes | SHA-256 |
|---|---:|---|
| `Ground037/Ground037_1K-JPG_AmbientOcclusion.jpg` | 612,112 | `8afe189ae915888551076cb279f6282c84255e4b2bdb2c4ce8c1c891074245ef` |
| `Ground037/Ground037_1K-JPG_Color.jpg` | 2,187,764 | `d92bec8a35b9cb16ec79b421ca0f572a7400286eae109beafa266629ef49a6cf` |
| `Ground037/Ground037_1K-JPG_Displacement.jpg` | 500,481 | `bc102168f5d014ce208ed5c1d9140c39513d29303e1b3436cb06c92c7780e419` |
| `Ground037/Ground037_1K-JPG_NormalGL.jpg` | 2,474,236 | `ea59dbdcfa5bf2f28bdd4aa896d4e5f96c4cce5939100dcc6db4bbbcdebfe38d` |
| `Ground037/Ground037_1K-JPG_Roughness.jpg` | 694,944 | `3786b088e981aae562f06b6477972d379cffd09a5cc542ab42f9ffd94f9bcb0e` |

### Metal032 (1K) - aluminium, hardware, gutters
- Source: https://ambientcg.com/view?id=Metal032
- Download: https://ambientcg.com/get?file=Metal032_1K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 24 in

| File | Bytes | SHA-256 |
|---|---:|---|
| `Metal032/Metal032_1K-JPG_Color.jpg` | 701,900 | `49493d6ade78ccbbbd270c6a15e4b4c9b1a097e66ddf28a1073de3e85712d9af` |
| `Metal032/Metal032_1K-JPG_Displacement.jpg` | 526,006 | `b8ce7b052ca7ae31d5adb7fbd51c6d1b19d69c0ba3ae622be5c2886a172eb821` |
| `Metal032/Metal032_1K-JPG_Metalness.jpg` | 4,257 | `843102638fa0a5bf897888868877efab8ccdc4cb84a48e57bdb52bfb30f5e714` |
| `Metal032/Metal032_1K-JPG_NormalGL.jpg` | 341,948 | `8537c1015de5cc33d20231e5b6aa27309edcb983e1c37e608d08bb00f733747d` |
| `Metal032/Metal032_1K-JPG_Roughness.jpg` | 404,875 | `55d3eee2b69008ad3701b18977495531d0e3515105102e56f40a4d1098d10bce` |

### Plaster001 (1K) - drywall, paint, stucco
- Source: https://ambientcg.com/view?id=Plaster001
- Download: https://ambientcg.com/get?file=Plaster001_1K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 60 in

| File | Bytes | SHA-256 |
|---|---:|---|
| `Plaster001/Plaster001_1K-JPG_Color.jpg` | 828,790 | `d3fe43282859ab7293ad41f2fa3c29f02df077e5bc326cf90a65cc588a4ac5a4` |
| `Plaster001/Plaster001_1K-JPG_Displacement.jpg` | 601,909 | `e022a44a2c2ce246de96594f0b7c75371ddd9f68a308d2bcb433131df76a278e` |
| `Plaster001/Plaster001_1K-JPG_NormalGL.jpg` | 2,091,491 | `ea293c335a0b9243f0a825573b81304b8f99e60b2c067e493d0792adf96dfc72` |
| `Plaster001/Plaster001_1K-JPG_Roughness.jpg` | 367,391 | `6028dbe3cb2ea250eacf3fb87d2c4e5ae8c2a7ff10ecad7883c27d721f2f8e88` |

### RoofingTiles003 (2K) - shingle roofing (closest CC0 square-tab match; no CC0 asphalt shingle set found)
- Source: https://ambientcg.com/view?id=RoofingTiles003
- Download: https://ambientcg.com/get?file=RoofingTiles003_2K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 60 in
- Resized: RoofingTiles003_2K-JPG_Displacement.jpg 2048->1024 (q90); RoofingTiles003_2K-JPG_Roughness.jpg 2048->1024 (q90)

| File | Bytes | SHA-256 |
|---|---:|---|
| `RoofingTiles003/RoofingTiles003_2K-JPG_Color.jpg` | 3,663,661 | `c521e33828696dfc678f7720784e982457bdf96e9dd12186cf24a74d72e3ee52` |
| `RoofingTiles003/RoofingTiles003_2K-JPG_Displacement.jpg` | 131,997 | `be106d94fc5fe5377ae5d393019609455f15e930e5fd4135dff8cb6afd0f5383` |
| `RoofingTiles003/RoofingTiles003_2K-JPG_NormalGL.jpg` | 7,948,742 | `141cc76ec70d8ee970161be0899c39bb3089255980fc65712d279d68d0478adc` |
| `RoofingTiles003/RoofingTiles003_2K-JPG_Roughness.jpg` | 476,646 | `6f2aa87cda7854e018df997edc469e3a4c26acbafbc8640cc84847f36f016a7d` |

### Wood049 (2K) - wood framing / lumber, deck and floor boards
- Source: https://ambientcg.com/view?id=Wood049
- Download: https://ambientcg.com/get?file=Wood049_2K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 48 in
- Resized: Wood049_2K-JPG_Displacement.jpg 2048->1024 (q90); Wood049_2K-JPG_Roughness.jpg 2048->1024 (q90)

| File | Bytes | SHA-256 |
|---|---:|---|
| `Wood049/Wood049_2K-JPG_Color.jpg` | 3,643,718 | `447ca1455fa88d37465319638f1c99107f02f50fcf491d3c15314658d21e4d5e` |
| `Wood049/Wood049_2K-JPG_Displacement.jpg` | 250,857 | `236fa5e57448642eece86a09fedddb1d95e19412a6472e050f5582e99d88204a` |
| `Wood049/Wood049_2K-JPG_NormalGL.jpg` | 6,538,352 | `8f2d5697c79927c85a10e48e82701a7054df77166d4654a2931e650f7f4c77f6` |
| `Wood049/Wood049_2K-JPG_Roughness.jpg` | 353,013 | `ccaef9d54f1c38a1e0f3ceca24752415e383e24d2d9a8ed4e65a1234344e5d0a` |

### Wood089 (1K) - plywood
- Source: https://ambientcg.com/view?id=Wood089
- Download: https://ambientcg.com/get?file=Wood089_1K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 48 in

| File | Bytes | SHA-256 |
|---|---:|---|
| `Wood089/Wood089_1K-JPG_Color.jpg` | 1,180,916 | `caa566c7f574f72fb61c5dff77743db6ad035764ceeee58c909bd3f76b6f88a9` |
| `Wood089/Wood089_1K-JPG_Displacement.jpg` | 716,640 | `641a387fd888bbff934914302ed875e9f52f32836893d0a135ee37a674403933` |
| `Wood089/Wood089_1K-JPG_NormalGL.jpg` | 1,878,363 | `74981780a8d1b196da674e642bab195f6cce55eaa025f38462c0dd6f3cffef5a` |
| `Wood089/Wood089_1K-JPG_Roughness.jpg` | 446,359 | `d3c4c1d6145652b64798653baa0128db228f3050ca85ecec7466b4817e39c626` |

### WoodSiding008 (2K) - lap / board siding
- Source: https://ambientcg.com/view?id=WoodSiding008
- Download: https://ambientcg.com/get?file=WoodSiding008_2K-JPG.zip
- Licence: CC0-1.0
- Real size per repeat (estimate): 48 in
- Resized: WoodSiding008_2K-JPG_AmbientOcclusion.jpg 2048->1024 (q90); WoodSiding008_2K-JPG_Displacement.jpg 2048->1024 (q90); WoodSiding008_2K-JPG_Roughness.jpg 2048->1024 (q90)

| File | Bytes | SHA-256 |
|---|---:|---|
| `WoodSiding008/WoodSiding008_2K-JPG_AmbientOcclusion.jpg` | 77,798 | `b78a6b5ba8b96739d3ceabdbf7e55334658628953b4e0fadc8345a25d8cccaeb` |
| `WoodSiding008/WoodSiding008_2K-JPG_Color.jpg` | 2,698,863 | `25d4f4fb7baf1604562c97ed87f7b04085df7e2014baf8a68fd7f2eec482893c` |
| `WoodSiding008/WoodSiding008_2K-JPG_Displacement.jpg` | 152,832 | `0ed78b3e59c40466cbe892c7d54d409a4ff8acb266f511e2d69bfcdb068c14f2` |
| `WoodSiding008/WoodSiding008_2K-JPG_NormalGL.jpg` | 7,306,189 | `872fdf2fb4db7e1f57cbae328f673dfc2d8295965497f5e228b06bb3d52451fe` |
| `WoodSiding008/WoodSiding008_2K-JPG_Roughness.jpg` | 168,592 | `118e5dd386e5d7fc4c51bbae95f1dd209270a657ff9eb8f261aea8b884263626` |

## PBR sets (Poly Haven)

### WhiteStucco02 (1K) - exterior stucco (rough render), task 6.3
- Source: https://polyhaven.com/a/white_stucco_02
- Download: https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/white_stucco_02/ (diff, nor_gl, rough, ao, disp `_1k.jpg`)
- Licence: CC0-1.0 (https://polyhaven.com/license)
- Authors (credit, not required): Dimitrios Savva
- Real size per repeat: 71 in (Poly Haven: 1.8 m)
- Shipped as downloaded (1K JPG, no edits); folder name WhiteStucco02, Poly Haven file names kept.

| File | Bytes | SHA-256 |
|---|---:|---|
| `WhiteStucco02/white_stucco_02_ao_1k.jpg` | 956,768 | `d62f66544379e3099781e6ec63be7e64f9064512501fd450ceb0bc837aa93277` |
| `WhiteStucco02/white_stucco_02_diff_1k.jpg` | 704,132 | `1bd4c13b65d5a56615ef14d077f39b8907a71ea7cea6c2414cf55f900d03adbc` |
| `WhiteStucco02/white_stucco_02_disp_1k.jpg` | 474,786 | `d4cd39b3cf14e5f9905acfb0feaa43a5e7618f5139257b6b232dab906399a97a` |
| `WhiteStucco02/white_stucco_02_nor_gl_1k.jpg` | 1,223,733 | `539f968b2e74f111e5c4624151c1313725f9e2234b87462f8c0793513bdee669` |
| `WhiteStucco02/white_stucco_02_rough_1k.jpg` | 453,400 | `2c147915ad5afaa1f43109c05a3a2bb1dfb685813829662706578d33f3b17a43` |

## HDRIs (Poly Haven)

### Kloofendal 48d Partly Cloudy (Pure Sky)
- Source: https://polyhaven.com/a/kloofendal_48d_partly_cloudy_puresky
- Download: https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloofendal_48d_partly_cloudy_puresky_2k.hdr
- Licence: CC0-1.0
- Authors (credit, not required): Greg Zaal, Jarod Guest

| File | Bytes | SHA-256 |
|---|---:|---|
| `hdri/kloofendal_48d_partly_cloudy_puresky_2k.hdr` | 5,451,493 | `5244534e9cf5b606f2ff513aa00ddb161b0a4826ffd88a0d3bd03ac29247d198` |

### Qwantani Dusk 2 (Pure Sky)
- Source: https://polyhaven.com/a/qwantani_dusk_2_puresky
- Download: https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/qwantani_dusk_2_puresky_2k.hdr
- Licence: CC0-1.0
- Authors (credit, not required): Greg Zaal, Jarod Guest

| File | Bytes | SHA-256 |
|---|---:|---|
| `hdri/qwantani_dusk_2_puresky_2k.hdr` | 4,612,798 | `440d1b5d29c79bea0985a13777642df6829e80399602a9d5f39bc20203ae6d1b` |

## Not covered by a CC0 set

- **Glass**: shaded procedurally (thin-pane Fresnel + transmission), no texture.
- **Asphalt shingles**: no CC0 asphalt-shingle set exists on ambientCG/Poly Haven (re-checked for task 6.4). Since task 7.2 shingle roofs are procedural asphalt 3-tab in shaders/material.glsl (own code, no texture files); RoofingTiles003 is no longer referenced by any material and is kept only until the owner decides to drop it.
- **Cut stone / fieldstone, doors, garage doors, foliage**: stay on the procedural `scene3d.texture_maps` fallback.

Total shipped asset bytes: 94,481,779 (90.1 MiB).

## Vegetation, props and decals (QB, qb-rend-veg) - `assets/veg/`

Baked once on QB's dev box (2026-11-30) by `python -m denngl_passes.veg_lib.bake` (dev-only, Pillow);
the app only loads the files below and never downloads anything. Props (AC unit, mailbox, trash
cans, satellite dish, utility pole, lines) are procedural geometry in `denngl_passes/veg_lib/lot.py`:
no asset files. No reference images of any kind were used for any texture.

### Sources (ambientCG, CC0 1.0)
- Licence: https://docs.ambientcg.com/license/ - "All ambientCG assets are provided under the Creative
  Commons CC0 1.0 Universal License" (checked 2026-11-30). Author (credit, not required): ambientCG / Lennart Demes.
- **LeafSet024** - https://ambientcg.com/a/LeafSet024 - download https://ambientcg.com/get?file=LeafSet024_1K-JPG.zip
  (zip SHA-256 `5038f0dfb53647b2eed16adb9043f530f82a4fde3321f91ae59df74ba2f7ace1`); used: `_Color.jpg`
  (`f5c6cbf36de217af8ae06cf5d7badd035e04c341594aa618abacc2a9d8dbb8c8`) and `_Opacity.jpg`
  (`1b8e15edfc3b28f7f7607097499768cc7110345a3611d9b75d4bf70c54faef0b`).
- **Bark012** - https://ambientcg.com/a/Bark012 - download https://ambientcg.com/get?file=Bark012_1K-JPG.zip
  (zip SHA-256 `6e26e4c24fe53cf564909b371afbfc84041d9077f39bf8eb4ae16951df1c4763`); used: `_Color.jpg`
  (`772d7a35b1d93bce6de7ad8adeabfb6cc126ba52d07b7c9103ed9a7e65dac577`).

### Shipped files
| File | Bytes | SHA-256 | Made from | Licence |
|---|---:|---|---|---|
| `veg/veg_leaf_atlas.png` | 687,211 | `cb9dc5dc3f41202024e92862a06ceb5707e924427e20efd0cc76c9f2289b9fe1` | broadleaf (dense v2: 620 leaves, opaque dark core, lobed outline, darker lower edge) + shrub clusters composited from LeafSet024 leaves; palm frond drawn procedurally | CC0-1.0 (derived from CC0) |
| `veg/veg_bark.jpg` | 47,880 | `bd3fa3b7c8f5d82570207aa8b4014051ab5abbc7c2c3802dab0747665a7bf140` | Bark012 Color, cropped/resized to 256x512, JPEG q85 | CC0-1.0 (derived from CC0) |
| `veg/veg_impostors.png` | 337,630 | `4fc56ce030f228c6549b187ebba7f82df18702a3d4f3dd212d366c046a80b696` | far-LOD cards: CPU side view of QB's 7 procedural mesh families (shade tree, palm, dome shrub, sabal, live oak, crepe myrtle, coontie) with the two files above; QB-15x10 re-bake: 1664x828, one aspect-fit cell per family on its crown bounds; QB-15x11 re-bake (same layout): Spanish moss baked as the shader's strands instead of solid veils QB-15x16 re-bake: 2596x1628 256-colour palette PNG with alpha (tRNS), 8 azimuth views per family (one strip each, cells on the crown's radial bound, longer side 320 px, shrubs 160) (x11: 533,020 B `58c9c6dd...63cf`; x10: 528,044 B `1caaa4a9...9aee`; x9: 1792x512 fixed 256x512 cells, 229,646 B `64f4381e...e667`; x7: 243,565 B `b99f6498...4321`; before x7: 3 cells / 105,095 B) | CC0-1.0 (derived) |
| `veg/decal_atlas.png` | 43,183 | `0f57f8cdcb4c350a4c32808d02fcf06127a947f2742da196c0734eee4713cbd5` | procedural (fixed seed): oil stain, crack, rust streak, dirt splash | CC0-1.0 (QB, original) |

Total `assets/veg/`: 1,311,294 bytes (1.25 MiB) after the QB-15x11 impostor re-bake (x10: 1,306,318; x9: 1,007,920; x7: 1,021,839; before x7: 883,369).

### Lot clutter and decals, QB-15x (GTA gap #9) - no new files
All procedural geometry in `denngl_passes/veg_lib/clutter.py` + `lot.py`, drawn into the existing
props mesh (no new draw call, no texture): wall hose reel / reel cart and hose, coir doormat,
terracotta pots with strap-leaf plants, precast concrete splash blocks under the scene's own
downspouts, leaf litter on the mulch beds.  Tire tracks and wall-base grime reuse the
`veg/decal_atlas.png` oil / dirt cells (re-verified unchanged 2026-11-30:
`0f57f8cdcb4c350a4c32808d02fcf06127a947f2742da196c0734eee4713cbd5`); drive expansion joints are the
existing procedural saw cuts in `lot._slab`.  No reference images of any kind were used.

| Item | Source | Licence |
|---|---|---|
| hose reel / cart, hose, doormat, pots + plants, splash blocks, leaf litter | procedural geometry (QB, code only, no file) | CC0-1.0 (QB, original) |
| tire tracks, wall grime | `veg/decal_atlas.png` (above, unchanged) | CC0-1.0 (QB, original) |

### Florida species, QB-15x7 - no new source files
Sabal palm, southern live oak with Spanish moss, crepe myrtle, hibiscus, coontie, firebush and
Indian hawthorn are procedural meshes (`denngl_passes/veg_lib/meshes.py`, fixed seeds) on the
three textures above.  Blooms and Spanish moss strands are drawn by the shaders
(`shaders/veg_leaf.glsl`, no texture).  The only changed file is `veg/veg_impostors.png`,
re-baked by `python -m denngl_passes.veg_lib.bake --impostors` from `veg_leaf_atlas.png` +
`veg_bark.jpg` (both unchanged; deterministic, same SHA-256 on every run).  No photographs or
reference images of any kind were used.

| Item | Source | Licence |
|---|---|---|
| sabal, live oak, Spanish moss, crepe myrtle, coontie meshes; dome shrub reused for hibiscus / firebush / Indian hawthorn | procedural geometry (QB, code only, no file) | CC0-1.0 (QB, original) |
| blooms (crepe myrtle, hibiscus, firebush, Indian hawthorn), moss strands | procedural in shader (QB) | CC0-1.0 (QB, original) |
| far-LOD cells for the new meshes | `veg/veg_impostors.png` (above, re-baked) | CC0-1.0 (derived) |

### Sabal fan leaves, QB-15x9 - no new source files
The sabal's 18 leaves are solid costapalmate fan blades (`meshes._fan`: 160 degree pleated,
V-folded blade, costa running into it, split tips) in two procedural materials (5 green, 6 dry):
a constant sRGB colour shared by the shader and the bake (`veg_leaf.glsl` FAN_RGB =
`bake.FAN_RGB` (92, 120, 69)), pleat shading and tip splits in the shader, no texture.  The
feather-frond texture is no longer used on the sabal.  `veg/veg_impostors.png` re-baked by
`python -m denngl_passes.veg_lib.bake --impostors` (deterministic: same SHA-256 on repeat runs).

| Item | Source | Licence |
|---|---|---|
| sabal fan blades (mesh, colour, pleats, tip splits) | procedural geometry + shader (QB, code only, no file) | CC0-1.0 (QB, original) |

### Impostor cells fitted to the crown, QB-15x10 - no new source files
`veg/veg_impostors.png` is now a packed atlas (`meshes.impostor_atlas`, deterministic shelf pack,
4 px transparent gutters): each mesh family has one aspect-fit cell on its baked side view's crown
bounds + 2% (longer side 512 px; 256 px for the dome shrub and the coontie), and the card shader
reads it through `u_card_uv` with `u_card_ext` = those bounds, so a far card is the near mesh's
size (the live oak's card was 48 x 97 ft at 256 x 512 with the tree in the bottom third; it is
now 48 x 29 ft at 512 x 302).  Re-baked by `python -m denngl_passes.veg_lib.bake --impostors` from
the two unchanged files above; same SHA-256 on repeat runs (checked by
`test_qb_veg_impostor_bake_deterministic` where Pillow is installed).

### Impostor moss strands, QB-15x11 - no new source files
Fix for gray blocks in far tree lines: the live oak's Spanish moss was baked as solid alpha-150
veils over each moss card, which the card's alpha test drew as opaque gray blocks.  The bake now
maps the shader's procedural strands (`bake.moss_alpha`, the numpy twin of `veg_moss_alpha`) onto
the moss cards.  Same atlas layout and size (1664x828); re-baked by `python -m
denngl_passes.veg_lib.bake --impostors` from the two unchanged files above, deterministic.

## Scan detail overlays (owner t809u, round 4) - `assets/pbr_detail/`

Used only as a high-passed luminance overlay on the baked procedural wainscot maps (`scene3d._scan_overlay`): no scan
colour is shipped into the picture, the user's colour stays. Both are ambientCG assets, **CC0 1.0** (commercial use, no
attribution, no payment); only the Color and Displacement maps are kept, unmodified 1K JPGs. Downloaded 2026-12-03.
The Concrete034, WhiteStucco02 and Metal032 sets under `assets/pbr/` (listed above) feed the same overlay for block,
stucco and metal panels.

### Bricks099 (1K) - stacked / ledge stone grain
- Source: https://ambientcg.com/view?id=Bricks099
- Download: https://ambientcg.com/get?file=Bricks099_1K-JPG.zip
- Licence: CC0-1.0 (https://docs.ambientcg.com/license/)

| File | Bytes | SHA-256 |
|---|---:|---|
| Bricks099_1K-JPG_Color.jpg | 1297436 | 421E62A2C053E957111A2736EC7F0A34300071F66A3B1244AF4E5BD7CF73517C |
| Bricks099_1K-JPG_Displacement.jpg | 362050 | 8C8E946EBC25B76F34E0E3D09A6DD3B8A2EF8D50FE44256F902546AFC7F61B56 |

### WoodSiding011 (1K) - weathered cedar shake grain
- Source: https://ambientcg.com/view?id=WoodSiding011
- Download: https://ambientcg.com/get?file=WoodSiding011_1K-JPG.zip
- Licence: CC0-1.0 (https://docs.ambientcg.com/license/)

| File | Bytes | SHA-256 |
|---|---:|---|
| WoodSiding011_1K-JPG_Color.jpg | 1126899 | A6A62B84ACD1604DF9CE823FCF96481584A82060C0953C7842F8EDD44D0F53DC |
| WoodSiding011_1K-JPG_Displacement.jpg | 399680 | 62878EC04422933B1F449AE60B5BE01076D99D5A39A40E61CE0C4224B43E0627 |
