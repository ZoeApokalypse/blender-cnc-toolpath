# SPDX-License-Identifier: GPL-3.0-or-later
"""Native Blender i18n translations (English source -> Simplified/Traditional Chinese & Japanese).

Automatically follows Blender's global `Preferences > Interface > Language` setting!
"""

import bpy

# Canonical English msgid -> (Simplified Chinese, Japanese)
_ENTRIES = {
    # Panel & Category Titles
    "CNC Toolpath": ("CNC 刀路", "CNC ツールパス"),
    "CNC Toolpath Generator": ("CNC 刀路生成器", "CNC ツールパス生成器"),
    "Object Status": ("物体状态", "オブジェクト状態"),
    "System & Cache": ("系统与缓存", "システムとキャッシュ"),

    # Quick Action / Assignment Operators
    "Edit Mode — Assign Faces": ("编辑模式 · 制作刀纹面", "編集モード · 加工面を割当"),
    "Smart Select": ("智能辅助选面", "スマート面選択"),
    "Pocket": ("凹腔", "ポケット"),
    "Flat Face": ("平面", "平面"),
    "Decorative Finish": ("装饰面", "装飾面"),
    "Sidewall": ("侧壁", "側壁"),
    "Fillet": ("圆角", "R面"),
    "Chamfer": ("倒角", "面取り"),
    "Restore Base Material": ("恢复为基础材质", "元マテリアルに戻す"),
    "Assign Pocket": ("制作凹腔刀路", "ポケット加工を割当"),
    "Assign Flat": ("制作平面刀路", "平面加工を割当"),
    "Assign Decorative": ("制作装饰面纹路", "装飾面加工を割当"),
    "Assign Sidewall": ("制作侧壁竖纹", "側壁縦縞を割当"),
    "Assign Fillet": ("制作圆角刀路", "フィレット加工を割当"),
    "Assign Chamfer": ("制作倒角刀路", "面取り加工を割当"),
    "Select Coplanar": ("选共面", "同一平面"),
    "Select Sidewalls": ("选侧壁", "側壁"),
    "Select Fillets": ("选圆角", "フィレット"),
    "Select Chamfers": ("选倒角", "面取り"),
    "Update Selected": ("更新所选", "選択を更新"),
    "Update All": ("更新全部", "すべて更新"),
    "Resync Base Material": ("从基础材质重新同步", "元マテリアルから再同期"),
    "Initialize / Upgrade System": ("初始化 / 升级刀路系统", "システム初期化・アップグレード"),

    # Presets
    "Machining Preset": ("加工工艺预设", "加工プリセット"),
    "Custom Presets": ("自定义预设", "カスタムプリセット"),
    "Apply": ("应用", "適用"),
    "Apply Preset": ("应用预设", "プリセット適用"),
    "Save Current as Preset": ("保存当前设置为预设", "現在設定をプリセット保存"),
    "Delete Custom Preset": ("删除当前自定义预设", "カスタムプリセット削除"),
    "Preset Name": ("预设名称", "プリセット名"),
    "Precision Flat Endmill (Ra 1.6)": ("精密平底立铣 (Ra 1.6 · 默认)", "精密フラットエンドミル (Ra 1.6)"),
    "High-Speed Mirror Finish (Ra 0.8)": ("高速精铣镜面 (HSM · Ra 0.8)", "高速鏡面仕上げ (HSM · Ra 0.8)"),
    "Face Mill Crosshatch (Fly Cutter)": ("大面飞刀面铣 (交叉弧纹)", "フェイスミル正面フライス (交差円弧)"),
    "Trochoidal HSM Clearing": ("摆线动态开粗 (月牙摆线)", "トロコイド高速荒加工 (三日月軌跡)"),
    "Heavy Roughing (Ra 6.3)": ("粗铣强刀纹 (Ra 6.3)", "荒加工・強ツールマーク (Ra 6.3)"),
    "Deep-Pocket Sidewall & Z-Steps": ("深腔侧壁精铣 (竖纹 + Z分层)", "深ポケット側壁仕上げ (縦縞 + Z段差)"),
    "Ball-Nose 3D Fillet & Chamfer": ("球刀圆角与 45° 倒角精加工", "ボールエンドミル R面・面取り仕上げ"),
    "CAM Pocket (Inside-Out · Const R)": ("CAM 恒定圆角 · 由内向外精铣", "CAM 一定R · 内から外へ仕上げ"),
    "Horology Perlage (Fish Scale)": ("腕表鱼鳞纹 (珍珠纹)", "時計ペルラージュ (鱗紋)"),
    "Côtes de Genève Stripes": ("日内瓦波纹 (瑞士条纹)", "コート・ド・ジュネーブ縞"),
    "Watchback Circular CD": ("表背同心 CD 纹 / 太阳纹", "裏蓋同心円 CD / スピン"),
    "Solar Guilloché Waves": ("机刻太阳波浪纹", "放射ギョーシェ波紋"),

    # Tab Section Headers & Hints
    "Toolpath Strategy": ("走刀策略", "加工戦略"),
    "Primary Profile": ("主刀纹形态", "基本ツールマーク形状"),
    "Feed Arcs & Micro Detail": ("底刃进给与微观细节", "底刃送り弧・微細ディテール"),
    "Shading & Bake Quality": ("光学反射与烘焙精度", "光学・ベイク品質"),
    "Tool Axis": ("侧壁刀轴", "工具軸方向"),
    "Macro Facets & Z Step-Down": ("宏观分面与 Z 向层切", "マクロ分割・Z方向切込み"),
    "Fine Flutes & Sheen": ("微观刃纹与反光", "微細刃紋・光沢"),
    "Fillet Strategy": ("圆角加工方式", "フィレット加工方式"),
    "Ball-Nose Scallop": ("球刀步距形态", "ボールエンドミル・カスプ"),
    "Micro Feed & Sheen": ("微进给与光学", "微細送り・光学"),
    "Chamfer Strategy": ("倒角加工方式", "面取り加工方式"),
    "Flute & Edge Marks": ("斜向刃纹与纵向刃痕", "斜め刃紋・縦方向エッジ痕"),
    "Select a mesh object to inspect or edit CNC parameters": ("请选择网格物体以查看或调整 CNC 参数", "メッシュオブジェクトを選択して CNC パラメータを編集"),
    "Not assigned on active object yet (assign in Edit Mode)": ("当前物体尚未分配此类面（可在编辑模式下分配）", "この加工面はまだ未割当です（編集モードで割当可能）"),
    "Auto Center + Offset · Counter-Clockwise": ("自动中心 + 偏移 · 逆时针连续螺旋", "自動中心 + オフセット · 反時計回り連続螺旋"),
    "Ready": ("正常", "正常"),
    "Needs Update": ("待更新", "要更新"),
    "Faces": ("面", "面"),
    "Groups": ("组", "グループ"),
    "No CNC toolpath objects in scene": ("场景中暂无 CNC 刀路物体", "シーン内に CNC ツールパス対象がありません"),
    "Distance Field Cache Folder": ("距离场贴图缓存目录", "距離場キャッシュフォルダ"),
    "Addon Version": ("插件版本", "アドオンバージョン"),
    "Active Tab": ("当前参数分页", "表示タブ"),
    "Active Object": ("当前物体", "アクティブ物体"),

    # Pocket / Flat Modes
    "Pocket Mode": ("凹腔模式", "ポケット加工モード"),
    "Flat Mode": ("平面模式", "平面加工モード"),
    "Contour Offset": ("沿边轮廓", "輪郭オフセット"),
    "Parallel Finish": ("平行精铣", "平行仕上げ"),
    "Continuous Spiral": ("连续螺旋", "連続スパイラル"),
    "Face Mill": ("面铣飞刀", "フェイスミル"),
    "Trochoidal HSM": ("摆线开粗", "トロコイド荒加工"),

    # CAM Contour Algorithm, Cutting Order & Roughness Gain
    "Contour Algorithm": ("轮廓距离场算法", "輪郭距離場アルゴリズム"),
    "Classic Distance Field": ("经典距离场 (定圆心)", "クラシック距離場 (固定中心)"),
    "CAM Constant Corner Radius": ("CAM 恒定圆角转弯 (动圆心)", "CAM 一定コーナーR (移動中心)"),
    "CAM Corner Radius (mm)": ("CAM 转弯圆角半径 (毫米)", "CAM コーナーR半径 (mm)"),
    "Cutting Order": ("走刀顺序", "加工順序"),
    "Outside-In": ("由外向内", "外から内へ"),
    "Inside-Out": ("由内向外", "内から外へ"),
    "Outer Finish Passes": ("外圈覆盖刀数", "外周仕上げパス数"),
    "Roughness Gain": ("粗糙度增益", "粗さゲイン"),
    "Roughness Gain Weight": ("粗糙度增益权重", "粗さゲイン重み"),

    # Per-Face-Group (Linked Flat) CAM Overrides (v2.5.1)
    "Face Groups (Linked Flat)": ("面组独立设置 (相连平展面)", "面グループ個別設定 (連結平坦面)"),
    "Face Group": ("面组", "面グループ"),
    "Follow Object": ("跟随物体默认", "オブジェクト設定を継承"),
    "Classic DF Tag": ("经典", "固定R"),
    "In-Out Tag": ("内→外", "内→外"),
    "Out-In Tag": ("外→内", "外→内"),
    "Select Face Group": ("选中面组", "面グループ選択"),
    "Pick Selected Face": ("吸取所选面", "選択面から取得"),
    "Pick from Selected Face": ("从所选面定位面组", "選択面からグループ特定"),
    "Reset Group Override": ("重置面组为默认", "グループ設定をリセット"),
    "Custom Corner Radius": ("自定义转弯圆角半径", "個別コーナーR半径"),
    "Custom Outer Passes": ("自定义外圈覆盖刀数", "個別外周仕上げパス数"),
    "Selected face does not belong to any baked Pocket or Flat group": (
        "当前选中的面不属于已烘焙的凹腔或平面面组",
        "選択中の面はベイク済みポケットまたは平面グループに属していません",
    ),
    "Highlight and select all faces belonging to this linked-flat face group in Edit Mode": (
        "在编辑模式下高亮选中该相连平展面组包含的所有面，方便辨认位置",
        "この連結平坦面グループに属するすべての面を編集モードでハイライト選択",
    ),
    "Focus the linked-flat face group containing the currently selected face in Edit Mode": (
        "根据编辑模式下当前选中的面，自动定位到对应的相连平展面组",
        "編集モードで選択中の面から対応する連結平坦面グループを自動選択",
    ),
    "Reset this linked-flat face group back to inheriting all object-level settings": (
        "将该面组的算法、圆角半径与走刀顺序全部重置为跟随物体默认",
        "この面グループのアルゴリズム・R半径・加工順序をすべて継承に戻す",
    ),
    "Override Classic Distance Field vs CAM Constant Corner Radius strictly for this linked-flat face group": (
        "仅针对当前相连平展面组单独切换“经典距离场 (定圆心)”与“CAM 恒定圆角转弯 (动圆心)”",
        "この連結平坦面グループのみでクラシック距離場と CAM 一定コーナーRを個別切替",
    ),
    "Turning corner arc radius for this linked-flat face group (click Refresh after changing)": (
        "当前面组专属的 CAM 转弯圆角半径（调整后点击右侧刷新生效）",
        "この面グループ専用の CAM コーナーR半径（変更後は更新ボタンで反映）",
    ),
    "Live real-time Outside-In / Inside-Out cutting direction override strictly for this face group": (
        "仅针对当前面组实时切换由内向外 / 由外向内走刀方向（无需重新烘焙，即时生效）",
        "この面グループのみで内から外／外から内の加工方向をリアルタイム個別切替（再ベイク不要）",
    ),
    "Number of outer contour finish passes overwriting the regularized inner core on this face group": (
        "当前面组在由内向外模式下用于覆盖内部规整核心的外圈精修刀数（实时生效）",
        "この面グループで内から外へ時に内部コアを上書きする外周仕上げパス数（リアルタイム反映）",
    ),
    "Override CAM turning corner radius strictly for this face group": (
        "为当前面组启用独立的 CAM 转弯圆角半径覆盖",
        "この面グループに個別の CAM コーナーR半径を適用",
    ),
    "Override Outer Finish Passes count strictly for this face group": (
        "为当前面组启用独立的外圈覆盖刀数",
        "この面グループに個別の外周仕上げパス数を適用",
    ),
    "Inherit the object-level Contour Algorithm": ("跟随物体级的轮廓距离场算法设置", "オブジェクト全体の輪郭距離場アルゴリズムを継承"),
    "Inherit the object-level Cutting Order": ("跟随物体级的走刀顺序设置", "オブジェクト全体の加工順序を継承"),
    "Choose Classic Distance Field (fixed outer corner centers) or CAM Constant Corner Radius (moving arc centers per pass)": (
        "选择“经典距离场”（转角圆心锚定最外圈轮廓）或“CAM 恒定圆角转弯”（每圈转弯保持恒定圆角半径且圆心随轮廓向内移动）",
        "クラシック距離場（外周固定中心）または CAM 一定コーナーR（各パスで一定R・移動中心）を選択",
    ),
    "Constant turning arc radius maintained across every contour pass with moving arc centers (click Refresh after changing)": (
        "每圈轮廓转折处始终保持的恒定转弯圆角半径，圆心随每圈向内移动直至中心（调整后点击右侧刷新生效）",
        "各輪郭パスで維持される一定コーナーR半径（中心が内側へ移動・変更後は更新ボタンで反映）",
    ),
    "Step-over cutting sequence: Outside-In or Inside-Out (later passes overwrite earlier passes; Inside-Out starts from a neat regularized core)": (
        "选择由外向内或由内向外走刀：模拟后走刀路覆盖先走刀路，由内向外时内部先走规整矩形/凸核再由外圈轮廓覆盖",
        "外から内へ／内から外へを選択：後パスが前パスを上書きし、内から外へでは規則的な内部コアから開始",
    ),
    "Number of outer contour passes wrapping bosses/holes that overwrite the regularized inner core in Inside-Out mode (0 = pure boundary offset)": (
        "由内向外模式下，沿真实外边界与凸台/孔洞精修并覆盖内部规整矩形刀路的外圈刀数（0 为纯轮廓向内偏置）",
        "内から外へモードで規則的な内部コアを上書きする外周仕上げパス数（0で純輪郭オフセット）",
    ),
    "Signed roughness offset added to blade-swept areas (negative = shinier burnished floor, positive = rougher matte cut)": (
        "让刀刃走过的地方粗糙度加上此增益值（可为负数：负值更亮更光滑，正值更哑更粗糙）",
        "刃が通過した面の粗さに加算するゲイン値（負値でより滑らか・正値でより粗く）",
    ),
    "Contrast weight separating blade-swept troughs from residual cusp ridges on both main toolpaths and feed arcs (0 = uniform, 1 = sharp trough isolation)": (
        "区分刀刃走过的地方与两条刀路之间残留峰的权重，同时作用于主刀纹与进给弧纹（0 为整体均匀叠加，1 为仅聚焦刀底谷区）",
        "刃通過面とパス間カスプ峰を分離する重み（主パスと送り弧の両方に作用・0=均一、1=谷部を鋭く分離）",
    ),

    # Pocket Parameters
    "Group Resolution": ("距离场分辨率", "距離場解像度"),
    "Stepover (mm)": ("刀路间距 (毫米)", "パス間隔 (mm)"),
    "Scallop Height (µm)": ("残留峰高 (微米)", "カスプ高さ (µm)"),
    "Normal Strength": ("法线强度", "ノーマル強度"),
    "Cutter Bluntness": ("刀具截面圆钝度", "刃先丸み度"),
    "Toolmark Realism": ("刀纹写实度", "ツールマーク写実度"),
    "Path Anisotropy": ("刀纹各向异性", "パス異方性反射"),
    "Bottom Feed Arcs": ("底刃进给弧纹", "底刃送り弧マーク"),
    "Feed / RPM (mm/tooth)": ("进给/转速比 (毫米/齿)", "送り/回転数比 (mm/刃)"),
    "Junction Mark": ("交汇接刀痕", "合流つなぎ目痕"),
    "Corner Smoothing (mm)": ("转角平滑 (毫米)", "コーナー平滑化 (mm)"),
    "Path Angle (°)": ("走刀角度 (度)", "パス角度 (°)"),
    "Center Offset X (mm)": ("中心 X 偏移 (毫米)", "中心 X オフセット (mm)"),
    "Center Offset Y (mm)": ("中心 Y 偏移 (毫米)", "中心 Y オフセット (mm)"),
    "Cutter Diameter (mm)": ("刀具直径 (毫米)", "工具径 (mm)"),
    "Feed per Rev (mm)": ("每转进给 (毫米)", "1回転送り (mm)"),
    "Trailing Crosshatch": ("后刀面交叉网纹", "後刃交差クロスハッチ"),

    # Sidewall Parameters
    "Sidewall Axis": ("侧壁刀轴", "側壁工具軸"),
    "Auto (Pocket Axis)": ("自动检测 (沿腔体轴)", "自動検出 (ポケット軸)"),
    "Macro Band Width (mm)": ("宏观条带宽度 (毫米)", "マクロ帯幅 (mm)"),
    "Facet Deflection (°)": ("分面偏转角 (度)", "ファセット偏角 (°)"),
    "Fine Flute Pitch (mm)": ("细刃纹间距 (毫米)", "微細刃紋ピッチ (mm)"),
    "Fine Flute Height (µm)": ("细刃纹高度 (微米)", "微細刃紋高さ (µm)"),
    "Sidewall Strength": ("竖纹强度", "側壁縦縞強度"),
    "Reflection Boost": ("反光强化", "反射強調"),
    "Z Step-Down (mm)": ("层切步距 (毫米)", "Z切込み間隔 (mm)"),
    "Z Step-Down Strength": ("层切痕强度", "Z段差痕強度"),
    "Flute Helix Angle (°)": ("刀刃螺旋角 (度)", "刃ねじれ角 (°)"),

    # Fillet Modes & Parameters
    "Fillet Mode": ("圆角模式", "フィレット加工方式"),
    "Ball-Nose Flowline": ("球刀等高流线", "ボールエンドミル流線"),
    "Form Radius Cutter": ("成型圆角刀", "コーナーR成型カッター"),
    "Swap Path Direction": ("切换走刀方向 (沿边/跨弧)", "パス方向切替 (沿い/横断)"),
    "Fillet Stepover (mm)": ("圆角步距 (毫米)", "フィレット間隔 (mm)"),
    "Ball Scallop (µm)": ("球刀峰高 (微米)", "ボールカスプ高さ (µm)"),
    "Cusp Bluntness": ("截面圆钝度", "カスプ丸み度"),
    "Micro Feed Marks": ("进给微纹强度", "微細送りマーク強度"),
    "Anisotropy": ("各向异性", "異方性反射"),

    # Chamfer Modes & Parameters
    "Chamfer Mode": ("倒角模式", "面取り加工方式"),
    "Single-Pass Chamfer": ("单刀成型倒角", "ワンパス面取り"),
    "Multi-Pass Stepped": ("多道分层倒角", "マルチパス段取り面取り"),
    "Flip Helix Direction": ("翻转斜纹方向", "斜め刃紋方向を反転"),
    "Chamfer Stepover (mm)": ("倒角分层步距 (毫米)", "面取りパス間隔 (mm)"),
    "Flute Feed Pitch (mm)": ("每齿斜纹间距 (毫米)", "刃送りピッチ (mm)"),
    "Flute Mark Height (µm)": ("斜纹峰高 (微米)", "斜め刃紋高さ (µm)"),
    "Longitudinal Edge Marks": ("纵向刃纹强度", "長手方向エッジ痕"),

    # Decorative Finish Modes & Parameters
    "Decorative Pattern": ("装饰纹路模式", "装飾パターン"),
    "Perlage (Fish Scale)": ("层叠鱼鳞纹 (珍珠纹)", "ペルラージュ (鱗紋)"),
    "Côtes de Genève": ("日内瓦波纹", "コート・ド・ジュネーブ"),
    "Circular CD / Sunburst": ("表背同心圆 / 太阳纹", "同心円 CD / サンバースト"),
    "Guilloché Waves": ("机刻波浪纹 (水波/麦穗)", "ギョーシェ波紋"),
    "Peacock Fan Scales": ("扇形叠弧波 (孔雀鳞)", "青海波 (扇形重ね弧)"),
    "Clous de Paris (Hobnail)": ("巴黎钉纹 (机刻菱格)", "クル・ド・パリ (鋲模様)"),
    "Circular Layout": ("环形排布 (围绕中心)", "円環レイアウト (中心基準)"),
    "Pattern Angle (°)": ("纹路角度 (度)", "パターン角度 (°)"),
    "Motif Geometry": ("纹样形态", "パターン形状"),
    "Pattern Scale (mm)": ("图案尺寸 (毫米)", "パターン寸法 (mm)"),
    "Scale Diameter (mm)": ("鱼鳞圆斑直径 (毫米)", "鱗円径 (mm)"),
    "Fan Diameter (mm)": ("扇弧直径 (毫米)", "扇弧径 (mm)"),
    "Stripe Width (mm)": ("日内瓦条带宽度 (毫米)", "ストライプ幅 (mm)"),
    "Wave Period (mm)": ("波浪周期 (毫米)", "波周期 (mm)"),
    "Hobnail Pitch (mm)": ("巴黎钉格间距 (毫米)", "鋲ピッチ (mm)"),
    "Scale Overlap": ("层叠重叠率", "重なり率"),
    "Arc Curvature": ("弧纹弯曲度", "円弧曲率"),
    "Wave Amplitude": ("波浪振幅", "波振幅"),
    "Wave Interlace": ("交错相位 (0=水波 / 0.5=麦穗)", "交差位相 (0=波 / 0.5=麦穂)"),
    "Swirl / Ray Angle (°)": ("放射倾角 (0°CD / 45°蜗牛 / 90°太阳)", "放射角度 (0°CD / 45°渦 / 90°太陽)"),
    "Micro-Grooves & Sheen": ("微纹深度与光泽", "微細溝と光沢"),
    "Micro-Groove Pitch (mm)": ("微槽间距 (毫米)", "微細溝ピッチ (mm)"),
    "Relief Depth (µm)": ("纹路深度 (微米)", "彫り深さ (µm)"),
    "Decorative Anisotropy": ("装饰各向异性", "装飾異方性反射"),
    "Sheen Contrast": ("光影反差", "光沢コントラスト"),
    "Convert selected faces into artistic CNC / horological decorative surfaces (Perlage, Geneva Stripes, CD/Sunburst, Guilloché)": (
        "将所选面制作成艺术装饰性 CNC / 高级制表纹路面（鱼鳞纹、日内瓦波纹、表背同心CD/太阳纹、机刻波浪纹、扇形叠弧、巴黎钉纹）",
        "選択面を装飾 CNC・高級時計仕上げに変換（ペルラージュ・ジュネーブ縞・CD/太陽紋・ギョーシェ波紋・青海波・鋲模様）",
    ),

    # Tooltips & Descriptions
    "Generate or update 2D distance fields and ribbon UVs for selected objects": (
        "为所选物体重新烘焙 2D 距离场贴图及侧壁/圆角/倒角坐标",
        "選択オブジェクトの 2D 距離場と側壁・フィレット・面取り UV を更新",
    ),
    "Update all CNC objects in the scene": (
        "批量更新场景中所有含 CNC 刀路的物体",
        "シーン内の全 CNC オブジェクトを一括更新",
    ),
    "Copy changes from base materials while preserving CNC shader wiring": (
        "从原始基础材质重新同步材质节点（兼容金属 BSDF 与原理化 BSDF）并保持刀路连接",
        "元マテリアルの変更を再同期（Metallic BSDF / Principled BSDF 対応）",
    ),
    "Initialize or rebuild shared CNC shader node groups and sync scene materials": (
        "初始化或重建所有共享 CNC 着色器节点组，并同步场景中的刀路材质",
        "共有 CNC シェーダーノードグループを初期化・再構築して再同期",
    ),
    "Convert selected faces into CNC pocket toolpath surfaces and bake 2D distance field": (
        "将所选面制作成凹腔刀路，并自动烘焙 2D 边界距离场与精确弧长坐标",
        "選択面をポケットツールパスに変換し、2D 距離場を自動ベイク",
    ),
    "Convert selected faces into CNC flat face toolpath surfaces (independent planar settings)": (
        "将所选面制作成独立平面刀路（复用凹腔全部 5 种走刀与弧纹算法，参数与凹腔相互独立）",
        "選択面を独立した平面加工に変換（ポケットと同じ全5モードを使用、設定は独立）",
    ),
    "Convert selected faces into CNC vertical sidewall surfaces with continuous arc-length UVs": (
        "将所选面制作成垂直侧壁竖纹，并生成连续弧长与刀轴切线坐标",
        "選択面を垂直側壁の縦縞加工に変換し、連続弧長 UV を生成",
    ),
    "Convert selected faces into CNC fillet surfaces (ball-nose scallop or form cutter)": (
        "将所选面制作成独立圆角曲面刀路（支持球刀等高流线与成型圆角刀）",
        "選択面を独立したフィレット曲面加工に変換（ボールエンドミル / R成型）",
    ),
    "Convert selected faces into CNC chamfer surfaces (45° helical bevel cutter)": (
        "将所选面制作成独立倒角斜面刀路（支持单刀斜向刃纹与多道分层倒角）",
        "選択面を独立した面取り斜面加工に変換（斜め刃紋 / マルチパス）",
    ),
    "Restore selected CNC faces back to their original base material": (
        "将所选的凹腔/侧壁/圆角/倒角面恢复为原始基础材质",
        "選択した CNC 加工面を元のベースマテリアルに戻す",
    ),
    "Expand selection to all coplanar faces on the same plane (±2°, ±0.25 mm)": (
        "基于当前所选面，一键扩展选中同一平面（±2°、±0.25mm）的所有共面凹腔",
        "選択面と同一平面（±2°、±0.25mm）のポケット面を一括選択",
    ),
    "Select all faces perpendicular to the active Sidewall Axis": (
        "按当前侧壁刀轴方向一键选中所有垂直侧壁面",
        "現在の側壁工具軸に垂直な側壁面を一括選択",
    ),
    "Expand selection along smoothly curved fillet strips without spilling onto flat faces": (
        "沿当前所选面自动扩展选中相连的平滑圆角曲面带，不蔓延至大平面",
        "選択面から滑らかなフィレット曲面帯を自動拡張選択（平面へ溢れない）",
    ),
    "Expand selection along narrow chamfer/bevel strips bounded by crisp crease edges": (
        "沿当前所选面自动扩展选中相连的倒角/沉头斜面带（遇折角自动停止）",
        "選択面から鋭角エッジで区切られた面取り・ザグリ斜面帯を自動選択",
    ),
    "Save all current CNC parameters as a reusable custom preset": (
        "将当前凹腔、侧壁、圆角与倒角的全部参数保存为永久自定义预设",
        "現在のポケット・側壁・フィレット・面取り設定をカスタムプリセットとして保存",
    ),
    "Delete the currently selected custom user preset": (
        "删除当前选中的自定义用户预设（内置预设不可删除）",
        "選択中のカスタムプリセットを削除（内蔵プリセットは削除不可）",
    ),
    "Apply the selected built-in or custom machining preset": (
        "将选中的内置或自定义加工工艺预设应用到当前场景与活动物体",
        "選択中の内蔵またはカスタム加工プリセットを適用",
    ),
    "Ratio of feed rate to spindle RPM (feed per tooth fz): smaller = denser arcs, larger = wider & more skewed cycloids": (
        "进给速度与刀具转速之比（每齿进给量 fz）：数值越小弧纹越密，越大越疏且次摆线偏斜越明显",
        "送り速度と回転数の比（1刃送り量 fz）：小さいほど密、大きいほど粗くサイクロイド傾斜が強調",
    ),
    "Strength of orthogonal non-circular cycloidal bottom-cutter micro-milling arcs (works across all 5 pocket modes)": (
        "刀头旋转叠加进给行进产生的正交次摆线底刃微铣削弧纹强度（全部 5 种凹腔模式均有效）",
        "回転＋送りで生じる直交サイクロイド底刃送り弧マークの強度（全5モード対応）",
    ),
    "Independent control for toolpath convergence / retract marks along medial-axis junctions (0 = completely clean)": (
        "独立控制沿边刀路中轴交汇处的接刀微痕强度（0 为完全干净无扩散）",
        "輪郭パス合流線（中心軸）のつなぎ目痕を独立調整（0で完全クリーン）",
    ),
    "Realism of per-pass depth/sheen variation and per-tooth runout (no blotchy noise)": (
        "控制真实逐刀微差、顺逆铣光泽反差与每齿跳动（不添加脏污噪波）",
        "パス毎の深さ・光沢差や刃振れのリアリティ（不自然なノイズなし）",
    ),
    "HSM corner-rounding radius for contour offsets (click Update after changing)": (
        "沿边轮廓内角 CAM 圆弧平滑半径（修改后请点击更新距离场生效）",
        "輪郭オフセット内角の HSM スムージング半径（変更後は更新を実行）",
    ),

    # Reports
    "Please select at least one face in Edit Mode": ("请先在编辑模式下选择至少一个面", "編集モードで少なくとも1つの面を選択してください"),
    "Preset saved": ("已保存自定义预设", "カスタムプリセットを保存しました"),
    "Preset deleted": ("已删除自定义预设", "カスタムプリセットを削除しました"),
    "Preset applied": ("已应用工艺预设", "加工プリセットを適用しました"),
    "Built-in presets cannot be deleted": ("内置预设不可删除", "内蔵プリセットは削除できません"),
    "Please enter a preset name": ("请输入预设名称", "プリセット名を入力してください"),
    "CNC Toolpath system initialized": ("已初始化 CNC 刀路系统", "CNC ツールパスシステムを初期化しました"),
    "Updated": ("已更新", "更新完了"),
    "Synced materials from base": ("已从基础材质同步材质", "元マテリアルから同期しました"),
    "Restored faces to base material": ("已恢复面为基础材质", "元マテリアルに復元しました"),
    "Selected faces": ("已选中面数", "面を選択しました"),
}


def _build_translations_dict():
    zh = {}
    ja = {}
    for en, (zh_txt, ja_txt) in _ENTRIES.items():
        zh[("*", en)] = zh_txt
        zh[("Operator", en)] = zh_txt
        ja[("*", en)] = ja_txt
        ja[("Operator", en)] = ja_txt
    return {
        "zh_HANS": zh,
        "zh_CN": zh,
        "zh_HANT": zh,
        "ja_JP": ja,
    }


TRANSLATIONS_DICT = _build_translations_dict()
TRANSLATION_DOMAIN = "cnc_toolpath"


def tr(msgid):
    """Translate a runtime dynamic message using Blender's active interface language."""
    return bpy.app.translations.pgettext_iface(msgid)


def register_translations():
    try:
        bpy.app.translations.unregister(TRANSLATION_DOMAIN)
    except Exception:
        pass
    bpy.app.translations.register(TRANSLATION_DOMAIN, TRANSLATIONS_DICT)


def unregister_translations():
    try:
        bpy.app.translations.unregister(TRANSLATION_DOMAIN)
    except Exception:
        pass
