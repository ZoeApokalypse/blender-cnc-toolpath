# CNC Toolpath Generator for Blender 5.2 LTS

![CNC Toolpath Generator Showcase](CNC_machining_marks.jpg)

A physically grounded procedural CNC machining & horological decorative toolmark generator addon for **Blender 5.2 LTS** (Cycles & EEVEE), featuring exact 2D Signed Distance Field (SDF) contour baking, non-circular cycloidal bottom-cutter feed arcs, infinite-resolution procedural decorative finishes (Perlage, Côtes de Genève, Circular CD / Snailing / Sunburst, Guilloché Waves, Peacock Fan Scales, Clous de Paris), per-island harmonic ribbon unwrapping, non-destructive BSDF blending, and native **English / 简体中文 / 日本語** UI localization.

一款面向 **Blender 5.2 LTS** 的物理级 CNC 机加工与高级制表艺术装饰刀纹生成插件。支持亚像素 2D 距离场烘焙、真实非正圆次摆线底刃进给弧纹、无需烘焙的纯程序化制表装饰纹路（鱼鳞纹、日内瓦波纹、同心 CD/蜗牛/太阳纹、机刻波浪与麦粒纹、孔雀扇鳞纹、巴黎钉纹）、调和条带展开与无损着色器叠加，快速还原铝件、腕表及精密金属件的真实切削与艺术装饰质感。

---

## Per-Face-Group CAM Overrides & Fixed Corner Feed Arcs (v2.5.1)

![Per-Linked-Flat-Group CAM Overrides, Adjustable Corner Radius & Continuous Corner Feed Arcs](CNC_v251_per_group_showcase.jpg)

*Top-left: Continuous cycloidal feed arcs across every 90° CAM corner and bolt-hole T-notch (v2.5.1 level-set tangential relaxation) · Top-right: Single object & single material slot per surface type with independent per-linked-flat-face-group overrides (center triangle `CAM R2.8mm`, side triangles `Classic DF`, bezel `CAM R1.6mm + Inside-Out`, lower step `Classic DF + Outside-In`) · Bottom: Adjustable turning corner radius (`R = 1.1 mm` vs `R = 3.2 mm`).*

---

## CAM Contour & Roughness Gain Showcase / CAM 工艺与粗糙度增益对比 (v2.5.0)

![CAM Constant Corner Radius, Inside-Out Cutting Order & Roughness Gain Showcase](CNC_v25_cam_comparison.jpg)

*Top-left: Classic Distance Field vs CAM Constant Corner Radius (moving arc centers) · Top-right: Outside-In vs Inside-Out (regularized core overwritten by outer contour passes) · Bottom-left: Roughness Gain (`0.0` / `-0.18` burnished gloss floor / `+0.26` matte cut floor) · Bottom-right: Close-up combining all v2.5.0 features.*

---

## Decorative Finish Showcase / 装饰面工艺展示 (v2.4.0)

![Decorative Finish 12-Pattern Horology Showcase](CNC_decorative_showcase.jpg)

*From top-left to bottom-right — Row 1: Linear Perlage, Circular Watch-Plate Perlage, Straight Côtes de Genève, Circular Côtes de Genève · Row 2: Watchback CD Turning (0°), Horological Snailing (45°), Radial Sunburst (90°), Linear Guilloché Water Waves · Row 3: Radial Solar Guilloché, Barleycorn (Grain d'Orge), Peacock Fan Scales (Seigaiha), Clous de Paris (Hobnail).*

---

## Features / 核心特性

- **6 Independent Per-Object Surface Types / 六大独立单物体加工类型**
  - **Pocket (`凹腔` / `_刀路`)** & **Flat Face (`平面` / `_平面`)**: Separate UV maps and 3-strip EXR distance-field caches so inner recessed pockets and outer planar faces run independent strategies on the same mesh. Supports **5 real-world milling modes**:
    - `Contour Offset` (沿边轮廓) — featuring selectable **`Classic Distance Field`** (`经典距离场 · 定圆心`) vs **`CAM Constant Corner Radius`** (`CAM 恒定圆角转弯 · 动圆心`, real morphological rolling-ball offsetting where every pass maintains an adjustable turning corner radius `r_c` with moving arc centers all the way to the core!) and **`Outside-In` / `Inside-Out`** (`由外向内 / 由内向外`) cutting order with pass-overwrite asymmetry and regularized inner core passes cleanly overwritten by outer finish passes (`Outer Finish Passes`).
    - **Per-Linked-Flat Face Group Overrides (`面组独立设置 · 相连平展面`)** *(New in v2.5.1)*: Even when multiple flat islands on the same object share the same `Pocket` or `Flat Face` surface type (and single material slot), each connected flat face group (matching `faces_select_linked_flat`) can independently override **`Classic Distance Field` vs `CAM Constant Corner Radius`**, **`CAM Corner Radius (mm)`**, and **`Outside-In` vs `Inside-Out`** cutting order (zero-rebake `< 1 ms` live switching via mesh face attributes, plus viewport `Select Face Group` / `Pick Selected Face` tools).
    - `Parallel Finish` (平行往复)
    - `Continuous Spiral` (连续螺旋)
    - `Face Mill` (面铣飞刀 + 后刀面交叉网纹)
    - `Trochoidal HSM` (摆线动态开粗)
  - **Decorative Finish (`装饰面` / `_装饰`)** *(New in v2.4.0)*: Pure procedural, infinite-resolution artistic CNC & Haute Horlogerie patterns (zero EXR bake required, live real-time tuning) with centroid-centered physical millimeter coordinates per island and MikkTSpace-free world-space tangent frames (`CNC_Decorative_U`). Supports **6 modes**:
    - `Perlage (Fish Scale)` (鱼鳞纹 / 珍珠纹 — true 12-tap painter's-order overlapping circles in linear rows or concentric watch-plate rings)
    - `Côtes de Genève` (日内瓦波纹 — straight & seamless circular stripes with sweeping cup-wheel micro-arcs, velvety satin crown, and crisp borders)
    - `Circular CD / Sunburst` (表背同心 CD 纹 / 蜗牛纹 / 太阳纹 — seamless continuous `Swirl / Ray Angle` from `0°` CD turning → `45°` Snailing → `90°` Radial Sunburst with zero `±π` seam)
    - `Guilloché Waves` (机刻波浪纹 — linear flowing Vagues & radial solar waves, plus `Wave Interlace` for diamond Barleycorn / Grain d'Orge moiré)
    - `Peacock Fan Scales` (孔雀扇鳞纹 — layered Seigaiha sculpted overlapping fan arches)
    - `Clous de Paris (Hobnail)` (巴黎钉纹 — 45° diamond-cut pyramidal hobnail grid with alternating diagonal facet anisotropy)
  - **Sidewall (`侧壁` / `_竖纹`)**: Per-island SVD auto-detection of the exact spindle axis (`Auto (Pocket Axis)` + manual `±X/±Y/±Z`), world-space orthogonal tangent projection (zero MikkTSpace corner flips), macro contour facets, helical peripheral flute marks, and Z-level step-down witness lines.
  - **Fillet (`圆角` / `_圆角`)**: Two-rail harmonic Laplace unwrapping on triangulated CAD meshes with `Ball-Nose Flowline` (球刀等高流线) and `Form Radius Cutter` (成型圆角刀) modes.
  - **Chamfer (`倒角` / `_倒角`)**: `Single-Pass Chamfer` (45° helical flute marks + longitudinal edge witness grooves) and `Multi-Pass Stepped` modes.
- **Physically Grounded Toolmark Optics / 物理级微观刀纹与光学**
  - True non-circular **cycloidal bottom-cutter feed arcs** controlled by `Feed / RPM (mm/tooth)` across all 5 planar modes — enhanced in **v2.5.1** with level-set-locked tangential harmonic relaxation so feed arcs remain 100% continuous around 90° CAM corners, multi-segment CAD fillets, and tight T-notches (plus 13×–31× faster multi-group CAM baking).
  - Independent `Junction Mark` (交汇接刀痕) control strictly confined to converging medial axes.
  - **Roughness Gain & Weight (`粗糙度增益` & `粗糙度增益权重`)** *(New in v2.5.0)*: Signed roughness gain (`-0.50` to `+0.50`) applied to blade-swept areas with bimodal contrast weight (`0.0` uniform → `0.5` linear → `1.0` crisp trough-vs-ridge isolation) acting simultaneously on both main toolpaths and orthogonal bottom-cutter feed arcs (and supported across Pocket, Flat, Sidewall, Fillet, and Chamfer).
  - **Non-destructive Universal BSDF Sync**: Works with **Metallic BSDF**, **Principled BSDF**, **Glossy BSDF**, and multi-BSDF `Mix Shader` trees while preserving pre-linked Normal/Bump maps, CurveMappings, hemisphere-aligned Tangents, Screen-blended Anisotropy, and strictly zero-mean symmetric Roughness blending (when `Roughness Gain = 0`).
- **Per-Object Isolation & 12 Built-In + Custom Presets / 单物体隔离与预设系统**
  - Surfaces of the same type on the same object share parameters across multiple material slots, while different objects (including `Shift+D` duplicates) stay completely isolated.
  - **12 built-in presets** (8 CNC machining including *CAM Pocket (Inside-Out · Const R)* + 4 horological decorative presets: *Horology Perlage*, *Côtes de Genève Stripes*, *Watchback Circular CD*, *Solar Guilloché Waves*) plus persistent custom JSON preset Save (`+`) / Delete (`-`) covering all 6 surface types.
- **Native Trilingual UI / 原生中·英·日三语联动**
  - Symmetric 2×3 surface selector automatically following Blender `Preferences > Interface > Language` (`en_US`, `zh_HANS`, `ja_JP`).
- **Real-World Reference Library / 真实参考图库**
  - Curated horological and decorative metalworking macro photographs documented in [`references/decorative/SOURCES.md`](references/decorative/SOURCES.md).

---

## Installation / 安装方法

1. Download the latest `cnc_toolpath_vX.Y.Z.zip` package from the [Releases](../../releases) page.
2. In **Blender 5.2 LTS**, open **Edit → Preferences → Add-ons** (编辑 → 偏好设置 → 插件).
3. Click the top-right dropdown **Install from Disk...** (从磁盘安装…) and select the downloaded `.zip` archive.
4. Enable **Material: CNC Toolpath Generator (CNC 刀路)**.
5. Open the **3D Viewport Sidebar (`N`) → CNC Toolpath** tab.

---

## Quick Start / 快速上手

1. Select a mesh object and enter **Edit Mode (`Tab`)**.
2. Select target faces (or use the built-in **Smart Select** helpers: `Coplanar`, `Sidewalls`, `Fillets`, `Chamfers`).
3. Click one of the 6 assignment buttons: **`Pocket`**, **`Flat Face`**, **`Decorative Finish`**, **`Sidewall`**, **`Fillet`**, or **`Chamfer`**.
4. Switch back to **Object Mode** and tune parameters live in the corresponding surface tab, or apply/save a **Machining Preset**.
5. After editing your base material, click **`Resync Base Material`** to sync updates non-destructively while keeping all CNC & decorative toolmark wiring intact.

---

## Compatibility / 兼容性

- **Blender**: 5.2 LTS (recommended)
- **Render Engines**: Cycles (CPU / CUDA / OptiX) and EEVEE

## License / 开源协议

Licensed under the [GNU General Public License v3.0 or later (GPL-3.0-or-later)](https://www.gnu.org/licenses/gpl-3.0.html), matching Blender's addon licensing.
