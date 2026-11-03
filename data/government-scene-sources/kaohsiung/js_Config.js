import { languageSelector } from "./LanguageSelector.js";
import { County, Administrative } from "./County.js";

export function InitUrlConfig() {
    const cfg = window.FRONTMAP_SERVER_CONFIG || {};

    window.URL_SET = {
        FRONT_MAP_URL: normalizeUrl(cfg.FRONT_MAP_URL),

        MAP_SERVER_URL: cfg.MAP_SERVER_URL,
        MAP_FUNC_URL: cfg.MAP_FUNC_URL,
        SYSTEM_MANAGER_URL: cfg.SYSTEM_MANAGER_URL,
        FRONT_WEB_URL: cfg.FRONT_WEB_URL,
        CAPABILITY: cfg.CAPABILITY,
        EDIT_SERVER: cfg.EDIT_SERVER,
        EDIT_SERVER_LIST: splitList(cfg.EDIT_SERVER_LIST),
        SEARCH_FROM_SQL: cfg.SEARCH_FROM_SQL,
        OVIEW_PROXY: cfg.OVIEW_PROXY,
        TEMPLATE: cfg.TEMPLATE,
        FLOOD_SERVICE: cfg.FLOOD_SERVICE,
        ELASTIC_SEARCH: cfg.ELASTIC_SEARCH
    };

    window.TERRAIN_SERVER = {
        IP: cfg.TERRAIN_IP || "127.0.0.1",
        PORT: Number(cfg.TERRAIN_PORT || 8080),
        NAME: cfg.TERRAIN_NAME || "2025_10M",
        PROXYURL_LIST: splitList(cfg.TERRAIN_PROXYURL_LIST),
        PROXYURL: cfg.TERRAIN_PROXYURL,
        ORIGINURL: [
            ...splitList(cfg.TERRAIN_ORIGINURL_LIST),
            window.location.origin
        ]
    };

    installTerrainProxyUrlNormalizer();
}


function installTerrainProxyUrlNormalizer() {
    const UrlManager = getTerrainUrlManagerConstructor();
    if (!UrlManager || UrlManager.__nlscProxyUrlNormalizerInstalled) return;

    const originalGetUrl = UrlManager.prototype.GetUrl;
    const originalGetRandUrl = UrlManager.prototype.GetRandUrl;

    UrlManager.prototype.GetUrl = function (...args) {
        return normalizeTerrainProxyUrlResult(originalGetUrl.apply(this, args));
    };

    UrlManager.prototype.GetRandUrl = function (...args) {
        return normalizeTerrainProxyUrlResult(originalGetRandUrl.apply(this, args));
    };

    UrlManager.__nlscProxyUrlNormalizerInstalled = true;
}

function getTerrainUrlManagerConstructor() {
    return window.CUrlManager
        || window.ov?.CUrlManager
        || window.ov?.Utilities?.CUrlManager
        || null;
}

function normalizeTerrainProxyUrlResult(value) {
    if (Array.isArray(value)) return value.map(normalizeDuplicatedTerrainProxyUrl);
    return normalizeDuplicatedTerrainProxyUrl(value);
}

function normalizeDuplicatedTerrainProxyUrl(value) {
    if (typeof value !== "string" || value.length === 0) return value;

    let result = value;
    let changed = false;

    do {
        changed = false;
        for (const proxyBaseUrl of getTerrainProxyBaseUrls()) {
            if (!startsWithIgnoreCase(result, proxyBaseUrl)) continue;

            const targetUrl = result.substring(proxyBaseUrl.length);
            if (!isKnownTerrainProxyTarget(targetUrl)) continue;

            result = targetUrl;
            changed = true;
            break;
        }
    }
    while (changed);

    return result;
}

function getTerrainProxyBaseUrls() {
    const urls = [];
    const values = [
        window.TERRAIN_SERVER.PROXYURL,
        ...window.TERRAIN_SERVER.PROXYURL_LIST
    ];

    for (const value of values) {
        const normalized = normalizeProxyBaseUrl(value);
        if (normalized && !urls.some(x => x.toLowerCase() === normalized.toLowerCase())) {
            urls.push(normalized);
        }
    }

    return urls;
}

function normalizeProxyBaseUrl(value) {
    if (!value) return "";

    try {
        return new URL(value, window.location.href).href.replace(/\/+$/, "") + "/";
    }
    catch {
        return "";
    }
}

function isKnownTerrainProxyTarget(value) {
    if (!value) return false;

    let url;
    try {
        url = new URL(value, window.location.href);
    }
    catch {
        return false;
    }

    const proxyHosts = getTerrainProxyBaseUrls()
        .map(proxyBaseUrl => new URL(proxyBaseUrl).host.toLowerCase());

    return proxyHosts.includes(url.host.toLowerCase())
        && /\/(?:oview5?|owm)\/(?=(?:wmts|docmd|scenelayer|oview)\b)/i.test(url.pathname);
}

function startsWithIgnoreCase(value, prefix) {
    return value.toLowerCase().startsWith(prefix.toLowerCase());
}

function splitList(value) {
    if (!value) return [];

    return value
        .split(",")
        .map(x => x.trim())
        .filter(x => x.length > 0);
}

function normalizeUrl(value) {
    if (!value) return "";

    return value.replace(/\\/g, "/").replace(/\/$/, "");
}

export function InitConfig() {
    //縣市代號
    window.COUNTY = County;

    //所有縣市的行政區 因為數量太多先獨立出去做使用
    window.ADMINISTRATIVE = Administrative;

    window.CENTER_POINT = [121.36314321789848, 23.86159985296858, 530822.650318753];
    window.DebugMode = false;

    //可顯示圖幅框清單
    window.EnableFrames = [
        "96232099", // 新北市
        "96221003", // 桃園市
        "95221060", // 新竹縣
        "95221079", // 新竹市
        "95222073", // 苗栗縣
        "95213048", // 台中市
        "95201062", // 南投縣
        "95213062", // 彰化市
        "95203012", // 雲林縣
        "94191008", // 嘉義市
        "94202074", // 嘉義縣
        "94184009", // 台南市
        "94182042", // 高雄市
        "94182040", // 屏東縣
        "97233050", // 基隆市
        "97221091", // 宜蘭縣
        "97204004", // 花蓮縣
        "96184085", // 台東縣
        "93203075", // 澎湖縣
        "90211027", // 金門縣
        "93252038"  // 連江縣
    ]

    window.MODELSET_LOCATE_PATH = {
        精緻建物列表: "./Data/Modelset_Locate/精緻建物列表",
        知名地標LOD3模型: "./Data/Modelset_Locate/知名地標LOD3模型"
    }

    window.MODELSET_LOCATE = {
    };

    window.DTM_ANALYSIS_LIST = [
        {
            title: "取得高程陰影圖影像",
            name: "hillshade",
            functionName: "getImageFile",
        },
        {
            title: "取得縱橫斷面座標資訊",
            name: "lineprofile",
            functionName: "getLineProfile",
        },
        {
            title: "取得路線剖面坐標資訊",
            name: "pathprofile",
            functionName: "getPathProfile",
        },
        {
            title: "取得八方位陰影圖影像",
            name: "hillshadeAz",
            functionName: "getImageFile",
        },
        {
            title: "取得透空度分析影圖影像",
            name: "getsvf",
            functionName: "getImageFile",
        },
        {
            title: "取得開闊度分析影圖影像",
            name: "openness",
            functionName: "getImageFile",
        },
        {
            title: "取得視域範圍分析",
            name: "viewshed",
            functionName: "getImageFile",
        },
        {
            title: "取得挖填方分析區域影像",
            name: "cutfill",
            functionName: "getImage",
        }, //2021新增
        {
            title: "取得坡向分級影像",
            name: "aspect",
            functionName: "getAspectImageFile",
            apikey: "876ffe86-718c-47e1-982f-1c6724a2e44e",
        },
        {
            title: "取得坡度分級影像地圖(6級)",
            name: "slope",
            functionName: "getSlopeImageFileLV6",
            apikey: "876ffe86-718c-47e1-982f-1c6724a2e44e",
        },
        {
            title: "取得坡度分級影像地圖(7級)",
            name: "slope",
            functionName: "getSlopeImageFileLV7",
            apikey: "876ffe86-718c-47e1-982f-1c6724a2e44e",
        },
        {
            title: "坡度大於30%分級影像地圖",
            name: "slope",
            functionName: "getSlopeImageFile30Percent",
            apikey: "876ffe86-718c-47e1-982f-1c6724a2e44e",
        },
        {
            title: "不同時期數值地形模型差異分析",
            name: "dtmdiff",
            functionName: "getDiffData",
        },
        {
            title: "等高線計算",
            name: "contour",
            functionName: "getImage",
        },
        {
            title: "災害潛勢坡度分級",
            name: "slope",
            functionName: "getImageDPLV6",
        },
    ];

    window.LOD1_ATTRIBUTE = [
        {
            name_key: "Atr_細緻度等級",
            column: "MODEL_LOD",
            index: 15,
            substitute: { 1: "LOD1", 2: "LOD2", 3: "LOD3" },
        },
        { name_key: "Atr_建物ID", column: "BUILD_ID", index: 1 },
        { name_key: "Atr_樓層數", column: "BUILD_NO", index: 12 },
        { name_key: "Atr_樓高(m)", column: "BUILD_H", index: 9 },
        {
            name_key: "Atr_建物高度來源",
            column: "H_SOURCE",
            index: 10,
            substitute: {
                0: "LiDAR產製DSM",
                1: "中大像幅航測影像密匹配成果",
                2: "1/1000地形圖樓層註記",
                3: "影像密匹配成果",
                4: "建物模型成果",
                5: "航測立體製圖搭配DEM萃取成果",
                6: "三維產權模型",
                7: "LiDAR點雲資料"
            },
        },
        {
            name_key: "Atr_建物高度獲得方式",
            column: "H_EXTRAC",
            index: 11,
            substitute: {
                0: "DSM最大與最小值分10層取眾數層",
                1: "DSM依樓層分層取眾數層",
                2: "樓層數註記換算",
                3: "建物模型高度萃取",
                4: "航測立體製圖搭配DEM萃取",
            },
        },
        {
            name_key: "Atr_建物框資料來源",
            column: "SOURCE",
            index: 6,
            substitute: {
                0: "1/1000地形圖",
                1: "臺灣通用電子地圖",
                2: "臺灣通用電子地圖建物框分戶成果",
                3: "其他機關產製建物模型成果",
                4: "航測立體製圖",
                5: "點雲產製建物模型",
                6: "三維地籍產權模型",
            },
        },
        { name_key: "Atr_建物框測製日期", column: "MDATE", index: 8 },
        { name_key: "Atr_建物模型產製日期", column: "M_MDATE", index: 14 },
        {
            name_key: "Atr_行政區",
            column: "COUNTY",
            index: 16,
            substitute: {
                A: "臺北市",
                F: "新北市",
                C: "基隆市",
                H: "桃園市",
                O: "新竹市",
                J: "新竹縣",
                G: "宜蘭縣",
                K: "苗栗縣",
                B: "臺中市",
                N: "彰化縣",
                M: "南投縣",
                P: "雲林縣",
                I: "嘉義市",
                Q: "嘉義縣",
                D: "臺南市",
                E: "高雄市",
                T: "屏東縣",
                X: "澎湖縣",
                U: "花蓮縣",
                V: "臺東縣",
                W: "金門縣",
                Z: "連江縣",
            },
        },
        {
            name_key: "Atr_產製單位",
            column: "M_SOURCE",
            index: 5,
            substitute: { "00": "國土測繪中心產製", 99: "其他機關產製" },
        },
        {
            name_key: "Atr_建築完成日",
            column: "建築完成日",
            showinAtr: false, //不要顯示在屬性查詢面板
        },
    ];
    window.LOD2_ATTRIBUTE = [
        {
            name_key: "Atr_細緻度等級",
            column: "MODEL_LOD",
            index: 15,
            substitute: { 1: "LOD1", 2: "LOD2", 3: "LOD3" },
        },
        { name_key: "Atr_建物ID", column: "BUILD_ID", index: 1 },
        { name_key: "Atr_樓層數", column: "BUILD_NO", index: 12 },
        { name_key: "Atr_樓高(m)", column: "BUILD_H", index: 9 },
        {
            name_key: "Atr_建物高度來源",
            column: "H_SOURCE",
            index: 10,
            substitute: {
                0: "LiDAR產製DSM",
                1: "中大像幅航測影像密匹配成果",
                2: "1/1000地形圖樓層註記",
                3: "影像密匹配成果",
                4: "建物模型成果",
                5: "航測立體製圖搭配DEM萃取成果",
                6: "三維產權模型",
                7: "LiDAR點雲資料"
            },
        },
        {
            name_key: "Atr_建物高度獲得方式",
            column: "H_EXTRAC",
            index: 11,
            substitute: {
                0: "DSM最大與最小值分10層取眾數層",
                1: "DSM依樓層分層取眾數層",
                2: "樓層數註記換算",
                3: "建物模型高度萃取",
                4: "航測立體製圖搭配DEM萃取",
            },
        },
        {
            name_key: "Atr_建物框資料來源",
            column: "SOURCE",
            index: 6,
            substitute: {
                0: "1/1000地形圖",
                1: "臺灣通用電子地圖",
                2: "臺灣通用電子地圖建物框分戶成果",
                3: "其他機關產製建物模型成果",
                4: "航測立體製圖",
                5: "點雲產製建物模型",
                6: "三維地籍產權模型",
            },
        },
        { name_key: "Atr_建物框測製日期", column: "MDATE", index: 8 },
        { name_key: "Atr_建物模型產製日期", column: "M_MDATE", index: 14 },
        {
            name_key: "Atr_行政區",
            column: "COUNTY",
            index: 16,
            substitute: {
                A: "臺北市",
                F: "新北市",
                C: "基隆市",
                H: "桃園市",
                O: "新竹市",
                J: "新竹縣",
                G: "宜蘭縣",
                K: "苗栗縣",
                B: "臺中市",
                N: "彰化縣",
                M: "南投縣",
                P: "雲林縣",
                I: "嘉義市",
                Q: "嘉義縣",
                D: "臺南市",
                E: "高雄市",
                T: "屏東縣",
                X: "澎湖縣",
                U: "花蓮縣",
                V: "臺東縣",
                W: "金門縣",
                Z: "連江縣",
            },
        },
        {
            name_key: "Atr_產製單位",
            column: "M_SOURCE",
            index: 5,
            substitute: { "00": "國土測繪中心產製", 99: "其他機關產製" },
        },
    ];

    window.LOD3_ATTRIBUTE = [
        { name_key: "Atr_建物名稱", column: "BUILDNAME", index: 2 },
        {
            name_key: "Atr_細緻度等級",
            column: "MODEL_LOD",
            index: 15,
            substitute: { 1: "LOD1", 2: "LOD2", 3: "LOD3" },
        },
        { name_key: "Atr_建物ID", column: "BUILD_ID", index: 1 },
        { name_key: "Atr_樓層數", column: "BUILD_NO", index: 12 },
        { name_key: "Atr_樓高(m)", column: "BUILD_H", index: 9 },
        {
            name_key: "Atr_建物高度來源",
            column: "H_SOURCE",
            index: 10,
            substitute: {
                0: "LiDAR產製DSM",
                1: "中大像幅航測影像密匹配成果",
                2: "1/1000地形圖樓層註記",
                3: "影像密匹配成果",
                4: "建物模型成果",
                5: "航測立體製圖搭配DEM萃取成果",
                6: "三維產權模型",
                7: "LiDAR點雲資料"
            },
        },
        {
            name_key: "Atr_建物高度獲得方式",
            column: "H_EXTRAC",
            index: 11,
            substitute: {
                0: "DSM最大與最小值分10層取眾數層",
                1: "DSM依樓層分層取眾數層",
                2: "樓層數註記換算",
                3: "建物模型高度萃取",
                4: "航測立體製圖搭配DEM萃取",
            },
        },
        {
            name_key: "Atr_建物框資料來源",
            column: "SOURCE",
            index: 6,
            substitute: {
                0: "1/1000地形圖",
                1: "臺灣通用電子地圖",
                2: "臺灣通用電子地圖建物框分戶成果",
                3: "其他機關產製建物模型成果",
                4: "航測立體製圖",
                5: "點雲產製建物模型",
                6: "三維地籍產權模型",
            },
        },
        { name_key: "Atr_建物框測製日期", column: "MDATE", index: 8 },
        { name_key: "Atr_建物模型產製日期", column: "M_MDATE", index: 14 },
        {
            name_key: "Atr_行政區",
            column: "COUNTY",
            index: 16,
            substitute: {
                A: "臺北市",
                F: "新北市",
                C: "基隆市",
                H: "桃園市",
                O: "新竹市",
                J: "新竹縣",
                G: "宜蘭縣",
                K: "苗栗縣",
                B: "臺中市",
                N: "彰化縣",
                M: "南投縣",
                P: "雲林縣",
                I: "嘉義市",
                Q: "嘉義縣",
                D: "臺南市",
                E: "高雄市",
                T: "屏東縣",
                X: "澎湖縣",
                U: "花蓮縣",
                V: "臺東縣",
                W: "金門縣",
                Z: "連江縣",
            },
        },
        {
            name_key: "Atr_產製單位",
            column: "M_SOURCE",
            index: 5,
            substitute: { "00": "國土測繪中心產製", 99: "其他機關產製" },
        },
        //{ name_key: "建物類別代碼", show: false },
        //{ name_key: "模型檔案名稱", show: false },
        //{ name_key: "建物框中心E坐標", show: false },
        //{ name_key: "建物框中心N坐標", show: false },
        //{ name_key: "建物框中心所在圖號", show: false },
        //{ name_key: "建物模型產製日期", show: false },
    ];

    window.ROAD_ATTRIBUTE = [
        { name_key: "Atr_道路模型ID", column: "AREAID" },
        { name_key: "Atr_路名", column: "RDNAMEALL_R" },
        {
            name_key: "Atr_道路分類碼",
            column: "ROADCLASS1_R",
            substitute: {
                HW: "國道",
                HU: "國道附屬道路",
                OE: "國道公務專用道路",
                RE: "市區快速道路",
                "1E": "省道快速公路",
                "1W": "省道",
                "1U": "省道共線",
                "2W": "縣(市)道",
                "2U": "縣(市)道共線",
                "3W": "鄉(區)道",
                "3U": "鄉(區)道共線",
                "4W": "產業道路",
                "4U": "產業道路共線",
                RD: "市區道路(路、街)",
                AL: "市區道路(巷、弄)",
                BR: "區塊道路",
                OR: "有路名但無法歸類",
                OT: "無路名",
            },
        },
        {
            name_key: "Atr_成果展示類型",
            column: "DISPLAYTYPE",
            substitute: {
                0: "平面道路(平貼圖臺地形展示)",
                1: "非平面道路(實際高程展示)",
            },
        },
        { name_key: "Atr_道路模型建置日期", column: "MMDATE" },
        {
            name_key: "Atr_平面資料來源",
            column: "PLSOURCE_R",
            substitute: {
                0: "立體製圖",
                1: "地測",
                2: "航拍正射數化",
                3: "引用1/1000地形圖",
                4: "引用門牌系統圖資",
                5: "引用1/5,000GIS資料庫資料",
                6: "引用其他圖資",
                7: "測繪車",
                8: "設計/竣工圖資",
                9: "衛照正射數化",
                10: "引用國土利用調查成果",
                11: "ADS立體製圖",
            },
        },
        { name_key: "Atr_平面資料建置時間", column: "PLMDATE_R" },
        {
            name_key: "Atr_高程資料來源",
            column: "ELSOURCE_R",
            substitute: {
                0: "內政部數值地形模型",
                1: "測繪車",
                2: "竣工圖資",
            },
        },
        { name_key: "Atr_高程資料建置時間", column: "ELMDATE_R" },
        { name_key: "Atr_縣市", column: "COUNTY_R" },
        { name_key: "Atr_基礎路段編碼", column: "LINKID" },
    ];
    window.SCENE_ATTRIBUTE = [
        { name_key: "Atr_行政區", column: "ENC_AREA" },
        { name_key: "Atr_樹種名稱", column: "ENC_TN" },
        { name_key: "Atr_樹籍身分證字號", column: "TREE_ID" },
        { name_key: "Atr_胸徑(cm)", column: "DBH" },
        { name_key: "Atr_樹高(m)", column: "HIGH" },
        { name_key: "Atr_調查日期", column: "SURVEYDATE" },
        { name_key: "Atr_X坐標(TWD97)", column: "X" },
        { name_key: "Atr_Y坐標(TWD97)", column: "Y" },
    ];

    //記得上面的BIM_ATTRIBUTE要把它解註解
    window.BIM_ATTRIBUTE = [
        { name_key: "Atr_建物ID", name: "ENT_ID", column: "ENT_ID" },
    ];

    // window.CITYGML_ATTRIBUTE = [
    //     {
    //         name_key: "縣市", column: "縣市", index: 4,
    //         substitute: { "": "尚無資料", A: "臺北市", F: "新北市", C: "基隆市", H: "桃園市", O: "新竹市", J: "新竹縣", G: "宜蘭縣", K: "苗栗縣", B: "臺中市", N: "彰化縣", M: "南投縣", P: "雲林縣", I: "嘉義市", Q: "嘉義縣", D: "臺南市", E: "高雄市", T: "屏東縣", X: "澎湖縣", U: "花蓮縣", V: "臺東縣", W: "金門縣", Z: "連江縣" }
    //     },
    //     { name_key: "棟次", column: "棟次", index: 5, substitute: { "": "尚無資料" } },
    //     { name_key: "收件年字號", column: "收件年字號", index: 6,substitute: { "": "尚無資料" } },
    //     { name_key: "登記日期", column: "登記日期", index: 7,substitute: { "": "尚無資料" } },
    //     { name_key: "主要建材", column: "主要建材", index: 10,substitute: { "": "尚無資料" } },
    //     { name_key: "總面積", column: "總面積", index: 11,substitute: { "": "尚無資料" } },
    //     { name_key: "使用執照號", column: "使用執照號", index: 12,substitute: { "": "尚無資料" } },
    //     { name_key: "完工日期", column: "完工日期", index: 13,substitute: { "": "尚無資料" } },
    //     { name_key: "建號母號", column: "建號母號", index: 1,substitute: { "": "尚無資料" } },
    // ]
    window.CITYGML_ATTRIBUTE = {
        FLOOR: [
            {
                name_key: "Atr_縣市",
                column: "縣市",
                index: 4,
                substitute: {
                    "": "尚無資料",
                    A: "臺北市",
                    F: "新北市",
                    C: "基隆市",
                    H: "桃園市",
                    O: "新竹市",
                    J: "新竹縣",
                    G: "宜蘭縣",
                    K: "苗栗縣",
                    B: "臺中市",
                    N: "彰化縣",
                    M: "南投縣",
                    P: "雲林縣",
                    I: "嘉義市",
                    Q: "嘉義縣",
                    D: "臺南市",
                    E: "高雄市",
                    T: "屏東縣",
                    X: "澎湖縣",
                    U: "花蓮縣",
                    V: "臺東縣",
                    W: "金門縣",
                    Z: "連江縣",
                },
            },
            { name_key: "Atr_棟次", column: "棟次", index: 5, substitute: { "": "尚無資料" } },
            {
                name_key: "Atr_收件年字號",
                column: "收件年字號",
                index: 6,
                substitute: { "": "尚無資料" },
            },
            { name_key: "Atr_登記日期", column: "登記日期", index: 7, substitute: { "": "尚無資料" } },
            { name_key: "Atr_主要建材", column: "主要建材", index: 10, substitute: { "": "尚無資料" } },
            { name_key: "Atr_總面積", column: "總面積", index: 11, substitute: { "": "尚無資料" } },
            {
                name_key: "Atr_使用執照號",
                column: "使用執照號",
                index: 12,
                substitute: { "": "尚無資料" },
            },
            { name_key: "Atr_完工日期", column: "完工日期", index: 13, substitute: { "": "尚無資料" } },
        ],
        BUILD: [
            {
                name_key: "Atr_縣市",
                column: "縣市",
                index: 4,
                substitute: {
                    "": "尚無資料",
                    A: "臺北市",
                    F: "新北市",
                    C: "基隆市",
                    H: "桃園市",
                    O: "新竹市",
                    J: "新竹縣",
                    G: "宜蘭縣",
                    K: "苗栗縣",
                    B: "臺中市",
                    N: "彰化縣",
                    M: "南投縣",
                    P: "雲林縣",
                    I: "嘉義市",
                    Q: "嘉義縣",
                    D: "臺南市",
                    E: "高雄市",
                    T: "屏東縣",
                    X: "澎湖縣",
                    U: "花蓮縣",
                    V: "臺東縣",
                    W: "金門縣",
                    Z: "連江縣",
                },
            },
            { name_key: "Atr_棟次", column: "棟次", index: 5, substitute: { "": "尚無資料" } },
            {
                name_key: "Atr_收件年字號",
                column: "收件年字號",
                index: 6,
                substitute: { "": "尚無資料" },
            },
            { name_key: "Atr_登記日期", column: "登記日期", index: 7, substitute: { "": "尚無資料" } },
            { name_key: "Atr_主要建材", column: "主要建材", index: 10, substitute: { "": "尚無資料" } },
            { name_key: "Atr_總面積", column: "總面積", index: 11, substitute: { "": "尚無資料" } },
            {
                name_key: "Atr_使用執照號",
                column: "使用執照號",
                index: 12,
                substitute: { "": "尚無資料" },
            },
            { name_key: "Atr_完工日期", column: "完工日期", index: 13, substitute: { "": "尚無資料" } },
        ],
        ALL: [
            {
                name_key: "Atr_縣市",
                column: "縣市",
                index: 4,
                substitute: {
                    "": "尚無資料",
                    A: "臺北市",
                    F: "新北市",
                    C: "基隆市",
                    H: "桃園市",
                    O: "新竹市",
                    J: "新竹縣",
                    G: "宜蘭縣",
                    K: "苗栗縣",
                    B: "臺中市",
                    N: "彰化縣",
                    M: "南投縣",
                    P: "雲林縣",
                    I: "嘉義市",
                    Q: "嘉義縣",
                    D: "臺南市",
                    E: "高雄市",
                    T: "屏東縣",
                    X: "澎湖縣",
                    U: "花蓮縣",
                    V: "臺東縣",
                    W: "金門縣",
                    Z: "連江縣",
                },
            },
            { name_key: "Atr_棟次", column: "棟次", index: 5, substitute: { "": "尚無資料" } },
            {
                name_key: "Atr_收件年字號",
                column: "收件年字號",
                index: 6,
                substitute: { "": "尚無資料" },
            },
            { name_key: "Atr_登記日期", column: "登記日期", index: 7, substitute: { "": "尚無資料" } },
            { name_key: "Atr_主要建材", column: "主要建材", index: 10, substitute: { "": "尚無資料" } },
            { name_key: "Atr_總面積", column: "總面積", index: 11, substitute: { "": "尚無資料" } },
            {
                name_key: "Atr_使用執照號",
                column: "使用執照號",
                index: 12,
                substitute: { "": "尚無資料" },
            },
            { name_key: "Atr_完工日期", column: "完工日期", index: 13, substitute: { "": "尚無資料" } },
            { name_key: "Atr_建號母號", column: "建號母號", index: 1, substitute: { "": "尚無資料" } },
            { name_key: "Atr_建號子號", column: "建號子號", index: 2, substitute: { "": "尚無資料" } },
            { name_key: "Atr_門牌", column: "門牌", index: 8, substitute: { "": "尚無資料" } },
            { name_key: "Atr_層次", column: "層次", index: 3, substitute: { "": "尚無資料" } },
            {
                name_key: "Atr_主要用途",
                column: "主要用途",
                index: 9,
                substitute: {
                    A: "住家用",
                    B: "商業用",
                    C: "工業用",
                    D: "農業用",
                    E: "農舍",
                    F: "住商用",
                    G: "住工用",
                    H: "工商用",
                    J: "共有部分",
                    K: "列管標準廠房",
                    L: "國民住宅",
                    M: "市場攤位",
                    P: "停車空間",
                    T: "其他",
                    Y: "見使用執照",
                    Z: "見其他登記事項",
                },
            },
        ],
    };

    window.ADMINISTRATIVE = {
        B: {
            Name: "臺中市",
            Admins: [
                "南區",
                "北區",
                "中區",
                "東區",
                "西區",
                "西屯區",
                "南屯區",
                "北屯區",
                "東勢區",
                "清水區",
                "沙鹿區",
                "梧棲區",
                "后里區",
                "神岡區",
                "潭子區",
                "大雅區",
                "外埔區",
                "大安區",
                "烏日區",
                "大肚區",
                "龍井區",
                "霧峰區",
                "太平區",
                "大里區",
                "新社區",
                "石岡區",
                "大甲區",
                "豐原區",
                "和平區",
            ],
        },
        All: {
            Name: "All",
            Admins: [
                "全部"
            ],
        }
    };
    window.LANDMARKBALL_ATTRIBUTE = [
        // { name_key: "Atr_ENT_ID", column: "ENT_ID" },
        { name_key: "Atr_所代碼", column: "所代碼" },
        { name_key: "Atr_段代碼", column: "段代碼" },
        { name_key: "Atr_建號段名", column: "建號段名" },
        { name_key: "Atr_建號", column: "建號" },
        { name_key: "Atr_建物門牌", column: "建物門牌" },
        { name_key: "Atr_登記日期", column: "登記日期" },
        { name_key: "Atr_登記原因名", column: "登記原因名" },
        { name_key: "Atr_主要用途名", column: "主要用途名",substitute: {
            A: "住家用",
            B: "商業用",
            C: "工業用",
            D: "農業用",
            E: "農舍",
            F: "住商用",
            G: "住工用",
            H: "工商用",
            J: "共有部分",
            K: "列管標準廠房",
            L: "國民住宅",
            M: "市場攤位",
            P: "停車空間",
            T: "其他",
            Y: "見使用執照",
            Z: "見其他登記事項",
            }
        },
        { name_key: "Atr_主要建材名", column: "主要建材名" },
        { name_key: "Atr_總面積", column: "總面積" },
        { name_key: "Atr_基地地號", column: "基地地號" },
        { name_key: "Atr_層數", column: "層數" },
        { name_key: "Atr_層次", column: "層次" },
        { name_key: "Atr_建築完成日", column: "建築完成日" },
        { name_key: "Atr_使用執照號", column: "使用執照號" },
        { name_key: "Atr_地址識別碼", column: "地址識別碼" },
        // { name_key: "Atr_X座標(TWD97)", column: "xcoord" },
        // { name_key: "Atr_Y座標(TWD97)", column: "ycoord" },
        // { name_key: "Atr_基地段名", column: "基地段名", substitute: { "": "尚無資料" } },
        // { name_key: "Atr_BUILD_ID", column: "BUILD_ID" },
    ];

    window.ActualPriceBALL_ATTRIBUTE = [
        { name_key: "Atr_門牌地址", column: "D門牌地址" },
        { name_key: "Atr_交易標的", column: "D交易標的" },
        { name_key: "Atr_建物型態", column: "D建物型態" },
        { name_key: "Atr_使用分區", column: "D使用分區" },
        { name_key: "Atr_總價(萬元)", column: "D總價" },
        { name_key: "Atr_單價(萬元/坪)", column: "D單價" },
        { name_key: "Atr_總面積(坪)", column: "D總面積" },
        { name_key: "Atr_樓別/樓層", column: "D樓別/樓層" },
        { name_key: "Atr_交易日期", column: "D交易日期" },
        { name_key: "Atr_建物格局", column: "D建物格局" },
        { name_key: "Atr_屋齡", column: "D屋齡" },
    ];

    window.DRILLCORE_ATTRIBUTE = [
        { column: "proj_no", name_key: "Atr_計畫編號" },
        { column: "hole_no", name_key: "Atr_鑽探編號" },
        { column: "deepth", name_key: "Atr_鑽探深度(M)" },
        { column: "code", name_key: "Atr_圖元代碼" },
        { column: "name_chinese", name_key: "Atr_地質分類" },
    ];

    [
        LOD1_ATTRIBUTE,
        LOD2_ATTRIBUTE,
        LOD3_ATTRIBUTE,
        ROAD_ATTRIBUTE,
        SCENE_ATTRIBUTE,
        //BIM_ATTRIBUTE,
        CITYGML_ATTRIBUTE.FLOOR,
        CITYGML_ATTRIBUTE.BUILD,
        CITYGML_ATTRIBUTE.ALL,
        LANDMARKBALL_ATTRIBUTE,
        DRILLCORE_ATTRIBUTE,
        ActualPriceBALL_ATTRIBUTE,
    ].forEach((ATTR) => {
        //外部要讀的物件型如
        // { name: "Atr_細緻度等級", column: "MODEL_LOD", index: 15, substitute: { 1: "LOD1", 2: "LOD2", 3: "LOD3" } },
        for (let col of ATTR) {
            Object.defineProperty(col, "name", {
                get: () => languageSelector.getWord(col.name_key),
            });
            // if(!!col.substitute_key){
            //     col.substitute = {};

            //     for(let sub_key in col.substitute_key){
            //         let sub_value = col.substitute_key[sub_key];
            //         Object.defineProperty(col.substitute,sub_key,{
            //             get:()=>languageSelector.getWord(sub_value)
            //         });
            //     }
            // }
        }
    });

    window.ACTUAL_PRICE_PARTITION = {
        A: "住家用",
        B: "商業用",
        C: "工業用",
        D: "農業用",
        E: "農舍",
        F: "住商用",
        G: "住工用",
        H: "工商用",
        J: "共有部分",
        K: "列管標準廠房",
        L: "國民住宅",
        M: "市場攤位",
        P: "停車空間",
        Y: "見使用執照",
        Z: "見其他登記事項",
    };

    // MODELSET SELECT MODE
    window.MODELSET_SELECT_MODE = {
        依整棟樓: 0,
        依樓層: 1,
        依住戶: 2,
    };

    window.MULTI_SELECT = [
        {
            layername: "金門精緻模型",
            col: "BUILDNAME",
            buildName: ["邱良功母節孝坊", "烈嶼東林宋代東井", "漢影雲根碣", "東溪鄭氏家廟"],
        },
        {
            layername: "109_W",
            col: "BUILDNAME",
            buildName: ["邱良功母節孝坊", "烈嶼東林宋代東井", "漢影雲根碣", "東溪鄭氏家廟"],
        },
    ];
    window.SELECT_GROUP = ["109_B"];

    window.CountyCode2RoadCounty = {
        //配合108道路的county欄位寫"臺北"，而不是"臺北市"
        A: "臺北",
        B: "臺中",
        C: "基隆市",
        D: "臺南",
        E: "高雄",
        F: "新北",
        G: "宜蘭縣",
        H: "桃園",
        J: "新竹縣",
        K: "苗栗縣",
        M: "南投縣",
        N: "彰化縣",
        P: "雲林縣",
        Q: "嘉義縣",
        T: "屏東縣",
        U: "花蓮縣",
        V: "臺東縣",
        X: "澎湖縣",
        W: "金門縣",
        Z: "連江縣",
        I: "嘉義市",
        O: "新竹市",
    };

    window.Road_Filter = [
        "road_connect_108_平面",
        "road_connect_108_高架",
        "road_connect_108_地下",
        "108橋墩",
        "108隧道guy",

        "109小批次道路",

        "road_connect_109_平面",
        "road_connect_109_非平面",

        "tunnel",
        "mask",

        "tunnel_KML",
        "mask_KML",

        "Road_Absolute_Wenshan_108",
        "Road_Absolute_NationalHighway",
        "Road_Absolute_Taichung_109",
    ];

    window.Road_Overlays = [
        { name: "臺灣通用電子地圖透明" },
        { name: "臺灣通用電子地圖EN(透明)" },
        { name: "臺灣通用電子地圖透明(無門牌)" },
    ];

    window.LayerWithCityGML = [{ layerTitle: "109_高雄市", cityGMLTitle: "高雄CityGML產權模型" }];

    window.EmptyTerrainInformation = {
        identifier: "terrain_empty",
        title: "empty",
        description: "無地形",
    };

    window.TerrainInformation = {
        empty: {
            identifier: "terrain_empty",
            title: "empty",
            title_en: "empty",
            description: "無地形",
            description_en: "No Terrain",
            informationPrint: false,
            optionPrint: false
        },
        build_114: {
            identifier: "2025_10M",
            title: "114建物",
            title_en: "114_Building Model",
            description: "2025年10米地形",
            description_en: "2025_10-Meters-Terrain",
            permissionNeed: false,
            informationPrint: true,
            optionPrint: true
        },
        build_112_113: {
            identifier: "2023_10M",
            title: "112/113建物",
            title_en: "112/113_Building Model",
            description: "2023年10米地形",
            description_en: "2023_10-Meters-Terrain",
            permissionNeed: false,
            informationPrint: true,
            optionPrint: true
        },
        build_110_111: {
            identifier: "2020_10M",
            title: "110/111建物",
            title_en: "110/111_Building Model",
            description: "2020年10米地形",
            description_en: "2020_10-Meters-Terrain",
            permissionNeed: false,
            informationPrint: true,
            optionPrint: true
        },
        build_108_109: {
            identifier: "2019_10M",
            title: "108/109建物",
            title_en: "108/109_Building Model",
            description: "2019年10米地形",
            description_en: "2019_10-Meters-Terrain",
            permissionNeed: false,
            informationPrint: true,
            optionPrint: true
        },
        road: {
            identifier: "2025_10M",
            title: "道路地形貼合版",
            title_en: "Road Model",
            description: "2025年10米地形",
            description_en: "2025_10-Meters-Terrain",
            permissionNeed: false,
            informationPrint: true,
            optionPrint: false
        },
        build_I3S_3DTiles_114: {
            identifier: "2025_20M",
            title: "114三維建物及道路之I3S/3DTies服務",
            title_en: "114_Building and road I3S/3DTiles",
            description: "2025年20米DTM",
            description_en: "2025_20-Meters-DTM",
            permissionNeed: true,
            informationPrint: true,
            optionPrint: true
        },
        build_I3S_3DTiles: {
            identifier: "2020_20M",
            title: "三維建物及道路之I3S/3DTies服務",
            title_en: "Building and road I3S/3DTiles",
            description: "2020年20米DTM",
            permissionNeed: true,
            informationPrint: true,
            optionPrint: true
        },
    };

    window.LayerTerrainMapping = [
        { titlePattern: /^114_.*/, terrainKey: "build_114" },
        { titlePattern: /^113_.*/, terrainKey: "build_112_113" },
        { titlePattern: /^112_.*/, terrainKey: "build_112_113" },
        { titlePattern: /^111_.*/, terrainKey: "build_110_111" },
        { titlePattern: /^110_.*/, terrainKey: "build_110_111" },
        { titlePattern: /^109_.*/, terrainKey: "build_108_109" },
        { titlePattern: /^108_.*/, terrainKey: "build_108_109" },
    ];

    window.LayerTerrainI3S3DTilesMapping = [
        { titlePattern: /^114_.*/, terrainKey: "build_I3S_3DTiles_114" },
        { titlePattern: /^113_.*/, terrainKey: "build_I3S_3DTiles" },
        { titlePattern: /^112_.*/, terrainKey: "build_I3S_3DTiles" },
        { titlePattern: /^111_.*/, terrainKey: "build_I3S_3DTiles" },
        { titlePattern: /^110_.*/, terrainKey: "build_I3S_3DTiles" },
        { titlePattern: /^109_.*/, terrainKey: "build_I3S_3DTiles" },
        { titlePattern: /^108_.*/, terrainKey: "build_I3S_3DTiles" },
    ];

    window.LayerTerrainRoadMapping = [
        { tagIncludes: "ROAD", terrainKey: "road" },
    ];

    window.BIM_indoor_location = [
        {
            LAYERNAME: "汐止國民運動中心完工",
        },
        {
            LAYERNAME: "營建署BIM_已完工",
        },
        {
            LAYERNAME: "光榮國小整建工程(施工端)",
        },
    ];

    window.PowType = {
        PIPELINE_A: "PIPELINE_A",
        PIPELINE_B: "PIPELINE_B",
        PIPELINE_D: "PIPELINE_D",
        PIPELINE_E: "PIPELINE_E",
        PIPELINE_F: "PIPELINE_F",
        PIPELINE_H: "PIPELINE_H",
    };
}
