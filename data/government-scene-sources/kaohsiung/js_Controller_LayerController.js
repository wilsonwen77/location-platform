import { LayerGroupModel } from "../LayerModel/LayerGroupModel.js";
import { I3SLayerModel } from "../LayerModel/I3SLayerModel.js";
import { Tiles3DLayerModel } from "../LayerModel/Tiles3DLayerModel.js";
import { SingleTileOverlayModel } from "../LayerModel/SingleTileOverlayModel.js";
import { BaseLayerModel } from "../LayerModel/BaseLayerModel.js";
import { OverlayWMTSModel } from "../LayerModel/OverlayWMTSModel.js";
import { languageSelector, LANGUAGE_LIST } from "../LanguageSelector.js";
import { Subject } from "../Utilities/Observer.js";

/**
 * @constructs LayerController
 * @param {Object} terrainView - terrainView物件。
 */
class LayerController {
    constructor(terrainView) {
        this.terrainView_ = terrainView;

        this.baseLayerList_ = []; //儲存底圖(按照指定順序)
        this.baseLayer_ = null;

        this.layerList_ = [];
        this.openedLayers_ = [];

        this.additionalLayers_ = [];

        this.informationStored_ = true; //若有設置getInformation方法, 是否要儲存圖層資訊

        this.autoThroughSurface = true; ///*todo*/自動判斷是否要開啟穿越地表, 若為true, 當有開啟管線圖層的時候會開啟穿越地表, 反之關閉
        this.subControllers_ = [];

        this.openedLayerChangeListener = []; //用來儲存"開啟圖層增加"事件的訂閱者
        this.selectMode = SELECT_MODE.NORMAL;
        this.attributePopup = null;

        this.landuseCount = 0;//透過此參數來決定按鈕的顯示或隱藏

        this.layerRemovedSubject = new Subject();
        this.layerOpenedSubject = new Subject();
        this.baseLayerChangeSubject = new Subject();

        Object.defineProperty(this, "subControllers", {
            get: function () { return this.subControllers_; }
        });
        //底圖列表
        Object.defineProperty(this, "baseLayerList", {
            get: function () { return this.baseLayerList_; }
        });
        //現在選取的底圖圖層
        Object.defineProperty(this, "baseLayer", {
            get: function () { return this.baseLayer_; }
        });
        //圖層列表
        Object.defineProperty(this, "layerList", {
            get: function () { return this.layerList_; }
        });
        //已開啟的3d圖層清單
        Object.defineProperty(this, "opened3dLayers", {
            get: function () { return this.openedLayers_.filter(function (layer) { return (layer.layerType !== LayerType.OVERLAY_WMTS); }); }
        });
        //已開啟的Overlay圖層清單
        Object.defineProperty(this, "openedOverlays", {
            get: function () { return this.openedLayers_.filter(function (layer) { return (layer.layerType === LayerType.OVERLAY_WMTS); }); }
        });
        //已開啟的ASC圖層清單
        Object.defineProperty(this, "openedASCs", {
            get: function () { return this.openedLayers_.filter(function (layer) { return (layer.layerType === LayerType.ASC); }); }
        });
        //已開啟的OVERLAY_VISUALIZED_DATA_GRID圖層清單(目前只有上傳ASC)
        Object.defineProperty(this, "openedUploadASCs", {
            get: function () { return this.openedLayers_.filter(function (layer) { return (layer.layerType === LayerType.OVERLAY_VISUALIZED_DATA_GRID); }); }
        });
        //已開啟的OVERLAY_VISUALIZED_DATA_GRID(NetCDF)圖層清單(此類目前特指NetCDF淹水圖層)
        Object.defineProperty(this, "openedNetCDFs", {
            get: function () { return this.openedLayers_.filter(function (layer) { return (layer.layerType === LayerType.NETCDF); }); }
        });
        //已開啟的圖層清單
        Object.defineProperty(this, "openedLayers", {
            get: function () { return this.openedLayers_; }
        });
        //外部新增的圖層清單
        Object.defineProperty(this, "additionalLayers", {
            get: function () { return this.additionalLayers_; }
        });
    }
    /**
     * 初始化LayerController，會做initBaseLayers以及initLayers兩件事，若呼叫此方法則無需再使用前述兩個方法初始化圖層
     * 註冊中英文語言底圖切換事件
     */
    init(readCookie) {
        this.initBaseLayers_();
        this.initLayers_();

        //註冊中英文語言底圖切換事件
        let BaseLayerSwitch = () => {
            let baseLayer;
            let isEN = false;
            switch (languageSelector.getCurrentLanguage()) {
                case LANGUAGE_LIST.en:
                    isEN = true;
                    baseLayer = this.findLayer_(this.baseLayerList_, "Taiwan e-Map", { layerType: LayerType.BASE, findLayerType: FindLayerType.TITLE });;
                    break;
                case LANGUAGE_LIST.zh_tw:
                    baseLayer = this.findLayer_(this.baseLayerList_, "臺灣通用電子地圖(等高線有門牌)", { layerType: LayerType.BASE, findLayerType: FindLayerType.TITLE });
                    break;
            }

            if (!baseLayer.isOpen_)
                baseLayer.openLayer();
        };
        BaseLayerSwitch();
        languageSelector.subscribeEvent("BaseLayerSwitch", BaseLayerSwitch);
    }
    /**
     * 初始化底圖列表
     */
    initBaseLayers_() {
        for (let i = 0; i < BASE_LAYERS[0].LAYERS.length; i++) {
            if (BASE_LAYERS[0].LAYERS[i].TYPE === LayerType.LAYER_GROUP) {
                this.baseLayerList_.push(new LayerGroupModel(BASE_LAYERS[0].LAYERS[i], this));
            }
            else {
                console.warn("new BaseLayerModel");// 這裡的else舊程式碼應該不會進
                this.baseLayerList_.push(new BaseLayerModel(BASE_LAYERS[0].LAYERS[i], this));
            }
        }

        this.getAllBaseLayer_().forEach(baseLayerModel => {
            //觀察者模式:設定觸發事件
            baseLayerModel.baseLayerOpenSubject.registerObserver((baseLayer)=>{
                this.baseLayer_ = baseLayer;
                this.baseLayerChangeSubject.notifyObservers(this.baseLayer_);
            })
            //所有觀察者模式的主體設定完再做設定預設底圖
            if (baseLayerModel.layerInfo.DEFAULT) {
                baseLayerModel.openLayer_();
            }
        });
    }
    /**
     * 初始化圖層列表
     */
    initLayers_() {
        for (let i = 0; i < LAYERS.length; i++) {
            if (LAYERS[i].TYPE === LayerType.LAYER_GROUP) {
                this.layerList_.push(new LayerGroupModel(LAYERS[i], this));
            }
            else if (LAYERS[i].TYPE === LayerType.OVERLAY_WMTS) {
                this.layerList_.push(new OverlayWMTSModel(LAYERS[i], this.terrainView_));
            }
        }
    }

    /**
     * 依據資料庫排序方式重新排序
     * 簡單來說是根據OrderList的階層建立空的物件，然後以Guid去搜尋圖層清單，找到對應物件，
     * 然後塞進建立空的物件內，並清除LAYERS陣列的資料(如果是群組的話)，再根據排序清單把LAYERS的內容建立起來
     * 最後把整個圖層清單根據排序清單建立起來
     * @param {Array} SourceLayerList 原始圖層物件
     * @param {Array} OrderList 排序清單
     * @param {Array} OutputLayer 輸出排序後的圖層清單
     */
    ReOrder(SourceLayerList, OrderList, OutputLayer) {
        //第X層的圖層物件，用於找到上一層的位置，目前最多10層，使用範圍是1~10，所以宣告11個，第0個沒有在用
        //例如第二層的LAYERS在LayersLocation[2].LAYERS
        let LayersLocation = new Array(11); 
        let LevelNumberOfPrevious = 1; //上一筆資料的LevelNumber
        let OperateLayer = OutputLayer; //當前操作的圖層

        for (let v2 of OrderList) {
            //找到目前排序符合的圖層物件
            let FoundLayer = this.FindLayer(v2.Guid, SourceLayerList.LAYERS);

            //FoundLayer是從原始.js裡面找到的物件
            //v2是資料庫的排序清單，裡面只有排序資訊

            if (FoundLayer == undefined) {
                //自訂資料夾
                FoundLayer = new Object();
                FoundLayer.TYPE = LayerType.LAYER_GROUP;
                FoundLayer.LAYERS = [];
            }

            //名稱改為自訂的
            FoundLayer.TITLE = v2.Title;
            if (v2.Title_EN != null && v2.Title_EN != "")
                FoundLayer.TITLE_EN = v2.Title_EN;

            if (v2.LevelNumber > LevelNumberOfPrevious) {
                //跳到下一層

                LayersLocation[LevelNumberOfPrevious] = OperateLayer; //更新第X層的圖層物件
                OperateLayer.LAYERS.push(FoundLayer); //圖層群組底下的項目新增找到的圖層

                //找到的圖層是否底下還有群組
                if (v2.IsGroup) {
                    FoundLayer.LAYERS = []; //清空原本群組底下的項目
                    OperateLayer = FoundLayer; //把當前操作的圖層改成找到的圖層，因為要跳下一層了
                }

                LevelNumberOfPrevious = v2.LevelNumber;
            }
            else if (v2.LevelNumber < LevelNumberOfPrevious) {
                //返回上面某一層

                OperateLayer = LayersLocation[v2.LevelNumber - 1]; //修改當前操作圖層
                OperateLayer.LAYERS.push(FoundLayer); //圖層群組底下的項目新增找到的圖層

                //找到的圖層是否底下還有群組
                if (v2.IsGroup) {
                    FoundLayer.LAYERS = []; //清空原本群組底下的項目
                    OperateLayer = OperateLayer.LAYERS[OperateLayer.LAYERS.length - 1]; //把當前操作的圖層改成新找到的圖層
                }

                LevelNumberOfPrevious = v2.LevelNumber;

            }
            else {
                //還在同一層

                //找到的圖層是否底下還有群組
                if (v2.IsGroup) {
                    FoundLayer.LAYERS = []; //清空原本群組底下的項目
                    OperateLayer = FoundLayer; //發現是群組時，就表示下一個是該群組下一層的，要更改當前操作群組
                    LayersLocation[v2.LevelNumber - 1].LAYERS.push(FoundLayer); //更新該圖層上一層的圖層物件為當前圖層，因為接下來可能準備填充該層的LAYERS
                }
                else {
                    OperateLayer.LAYERS.push(FoundLayer); //圖層群組底下的項目新增找到的圖層
                }
            }
        }
    }

    /**
     * 尋找Layer物件，以遞迴方式找出該Guid的圖層物件
     */   
    FindLayer(Guid, SourceLayerList) {
        for (let v1 of SourceLayerList) {
            if (v1.GUID == Guid) {
                return jQuery.extend(true, {}, v1);
            }

            if (v1.TYPE == LayerType.LAYER_GROUP) {
                let Tmp = this.FindLayer(Guid, v1.LAYERS);
                if (Tmp != undefined)
                    return Tmp;
            }
        }

        return undefined;
    }



    layerOpenedCallback_(layerModel) {
        this.openedLayers_.push(layerModel);
        this.layerOpenedSubject.notifyObservers(layerModel);
        for (let index = 0; index < this.openedLayerChangeListener.length; index++) {
            this.openedLayerChangeListener[index]();
        }
        this.updateHideMode();
        //顯示國土利用按鈕     
        if (layerModel.layerInfo.TITLE?.indexOf("國土利用") > -1) {
            this.landuseCount += 1;
            if (this.landuseCount == 1) {
                let btnlanduse0 = document.getElementById("Land-use0-function");
                btnlanduse0.style.display = "block";
            }
        }
    }
    /**
     * 加入listener以訂閱"開啟圖層增加"事件
     * @param {function} listener
     */
    AddOpenedLayerChangeListener(callback) {
        this.openedLayerChangeListener.push(callback);
        // return ()=>{
        //     this.openedLayerChangeListener = this.openedLayerChangeListener.filter(e=>e!==callback);
        // };
    }
    onLayerRemoved_(layerModel) {
        let index = this.openedLayers_.indexOf(layerModel);
        let additionalIndex = this.additionalLayers_.indexOf(layerModel);
        this.openedLayers_.splice(index, 1);
        if (additionalIndex !== -1)
            this.additionalLayers_.splice(additionalIndex, 1);
        this.layerRemovedSubject.notifyObservers(layerModel);

        //顯示國土利用按鈕     
        if (layerModel.layerInfo.TITLE?.indexOf("國土利用") > -1) {
            this.landuseCount -= 1;
            if (this.landuseCount == 0) {
                let btnlanduse0 = document.getElementById("Land-use0-function");
                btnlanduse0.style.display = "none";
                let btnlanduse1 = document.getElementById("Land-use1-function");
                btnlanduse1.style.display = "none";
                let btnlanduse2 = document.getElementById("Land-use2-function");
                btnlanduse2.style.display = "none";
                let btnlanduse3 = document.getElementById("Land-use3-function");
                btnlanduse3.style.display = "none";
            }
        }
    }
    /**
     * 先不做
     */
    setLayerAcivities(callback) {
        if (callback instanceof Function) {
            //for(let i=0;i<)
            callback(layer, function () { }, function () { });
        }
        else {
            console.error("setLayerAcivities輸入參數不正確!");
        }
    }
    /**
     * 尋找指定圖層，並回傳LayerModel物件
     * @param {string} title 要尋找的圖層title。
     * @param {LayerType} layerType 目標圖層的layerType，若沒有給則會回傳最先找到的LayerModel。
     */
    findLayer(layername, parameter) {
        if (parameter === undefined)
            parameter = {};

        if (parameter.findLayerType === undefined)
            parameter.findLayerType = FindLayerType.TITLE; //++LAYERNAME







        //if (parameter.layerType === undefined) {
        //let layer = this.findLayer_(this.layerList_, layername);
        //if (layer === null)
        //    layer = this.findLayer_(this.additionalLayers_, layername);
        //return layer;
        //}
        //else {
        let layer = this.findLayer_(this.layerList_, layername, parameter);
        if (layer === null)
            layer = this.findLayer_(this.additionalLayers_, layername, parameter);
        return layer;
        //}
    }
    /**
     * 尋找指定圖層，並回傳LayerModel物件，沒有找到時回傳null。
     * @param {Array} layerList - 要尋找的圖層清單。
     * @param {string} title - 要尋找的圖層title。
     * @param {LayerType} layerType - 目標圖層的layerType，若沒有給則會回傳最先找到的那個。
     */
    findLayer_(layerList, layername, parameter) {
        for (let i = 0; i < layerList.length; i++) {
            if (layerList[i] instanceof LayerGroupModel && !layerList[i].isGroupLayer) {
                let layer = this.findLayer_(layerList[i].layers, layername, parameter);
                if (layer !== null)
                    return layer;
            }
            else if (parameter.layerType === undefined && layerList[i][parameter.findLayerType] === layername) {
                return layerList[i];
            }
            else if (layerList[i].layerType === parameter.layerType && layerList[i][parameter.findLayerType] === layername) {
                return layerList[i];
            }
        }
        return null;
    }
    /**
     * 尋找指定圖層Guid，並回傳LayerModel物件，沒有找到時回傳null。
     * @param {Array} layerList - 要尋找的圖層清單。
     * @param {string} title - 要尋找的圖層title。
     */
    findLayer_ByGuid(layerList, guid) {
        for (let i = 0; i < layerList.length; i++) {
            if (layerList[i] instanceof LayerGroupModel && !layerList[i].isGroupLayer) {
                let layer = this.findLayer_ByGuid(layerList[i].layers, guid);
                if (layer !== null)
                    return layer;
            }
            else if (layerList[i].layerInfo?.Guid === guid) {
                return layerList[i];
            }
            else if (layerList[i].layerInfo?.Guid === guid) {
                return layerList[i];
            }
        }
        return null;
    }
    /**
     * 取得狀態還原的所有候選；資料夾向下搜尋，組合圖層保留為單一候選。
     */
    findLayersForStatus_(layerList) {
        let layers = [];
        for (let i = 0; i < layerList.length; i++) {
            if (layerList[i] instanceof LayerGroupModel && !layerList[i].isGroupLayer) {
                layers = layers.concat(this.findLayersForStatus_(layerList[i].layers));
            }
            else {
                layers.push(layerList[i]);
            }
        }
        return layers;
    }
    /**
     * 只還原能唯一識別的圖層；舊字串只作 title 比對，不作 LayerName 比對。
     */
    resolveLayerStatus_(savedLayer, version) {
        const warn = (reason, count) => {
            console.warn("略過圖層狀態還原：" + reason, {
                title: typeof savedLayer === "string" ? savedLayer : savedLayer?.title,
                layerName: savedLayer?.layerName,
                id: savedLayer?.id,
                guid: savedLayer?.guid,
                candidateCount: count
            });
        };
        const layers = this.findLayersForStatus_(this.layerList_);
        if (version === undefined) {
            if (typeof savedLayer !== "string" || savedLayer === "") {
                warn("舊版紀錄必須是非空的 title 字串。");
                return null;
            }
            const matches = layers.filter(layer => layer.title === savedLayer);
            if (matches.length === 1)
                return matches[0];
            warn("舊版 title 找不到唯一圖層。", matches.length);
            return null;
        }
        if (version !== 2 || savedLayer === null || typeof savedLayer !== "object" || Array.isArray(savedLayer)) {
            warn("不支援的版本或圖層紀錄格式。");
            return null;
        }

        const hasValue = value => value !== undefined && value !== null && value !== "";
        const hasGuid = hasValue(savedLayer.guid);
        const hasId = hasValue(savedLayer.id);
        const hasUrl = savedLayer.url !== undefined && savedLayer.url !== null;
        const getUrl = layer => layer.url ?? layer.resourceUrl;
        let candidates = [];
        if (hasValue(savedLayer.layerName)) {
            candidates = layers.filter(layer => layer.layerName === savedLayer.layerName);
        }
        // 空 URL 可與 ID 組合同站台服務，但不能單獨作為圖層識別。
        else if (hasId || hasValue(savedLayer.url)) {
            candidates = layers.filter(layer =>
                (!hasId || layer.id === savedLayer.id) &&
                (!hasUrl || getUrl(layer) === savedLayer.url));
        }

        if (candidates.length === 1) {
            const candidateGuid = candidates[0].layerInfo?.Guid;
            // 識別欄位若已被重新指派，不能忽略與已保存 Guid 的明確衝突。
            if (!hasGuid || !hasValue(candidateGuid) || candidateGuid === savedLayer.guid)
                return candidates[0];
        }
        else if (candidates.length > 1) {
            if (hasGuid) {
                const guidMatches = candidates.filter(layer => layer.layerInfo?.Guid === savedLayer.guid);
                if (guidMatches.length === 1)
                    return guidMatches[0];
                if (guidMatches.length > 1)
                    candidates = guidMatches;
            }
            const matches = candidates.filter(layer =>
                (!hasValue(savedLayer.layerType) || layer.layerType === savedLayer.layerType) &&
                (!hasValue(savedLayer.title) || layer.title === savedLayer.title) &&
                (!hasId || layer.id === savedLayer.id) &&
                (!hasUrl || getUrl(layer) === savedLayer.url));
            if (matches.length === 1)
                return matches[0];
        }

        // LayerName 或 ID/URL 無法唯一識別時，以選單設定的 Guid 作最後比對。
        if (hasGuid) {
            const matches = layers.filter(layer => layer.layerInfo?.Guid === savedLayer.guid);
            if (matches.length === 1)
                return matches[0];
        }
        warn("找不到唯一且識別資料一致的圖層。", candidates.length);
        return null;
    }
    /**
     * 取得指定圖層種類的圖層列表
     * @param {enum} layerType - 指定的圖層種類
     */
    getLayers(layerType) {
        let layers = this.getLayers_(this.layerList_, layerType);
        layers = layers.concat(this.getLayers_(this.additionalLayers_, layerType));

        return layers;
    }
    getLayers_(layerList, layerType) {
        let layers = [];
        for (let i = 0; i < layerList.length; i++) {
            if (layerList[i] instanceof LayerGroupModel && !layerList[i].isGroupLayer) {
                layers = layers.concat(this.getLayers_(layerList[i].layers, layerType));
            }
            else if (layerType === undefined || layerList[i].layerType === layerType) {
                layers.push(layerList[i]);
            }
        }
        return layers;
    }
    getAllBaseLayer_(){
        let getLayerInLayer = (layers)=>{
            return layers.map(e=>{
                if(e.layers != undefined){
                    return getLayerInLayer(e.layers);
                }else{
                    return e;
                }
            }).flat(Infinity);
        }
        return getLayerInLayer(this.baseLayerList_);
    }
    getBaseLayerByID_(name){
        let allBaseLayer = this.getAllBaseLayer_();
        return allBaseLayer.find(layer=>layer.title == name);
    }
    /**
     * 設定是否要在離開網頁前自動儲存圖臺資訊到localStorage
     * @param {bool} setValue - 是否要在離開網頁前自動儲存圖臺資訊到localStorage。
     * @param {string} name - 儲存的名稱。
     */
    saveStatusOnClose(setValue, name) {
        if (setValue) {
            if (name === undefined)
                name = "PGDefault";
            window.onbeforeunload = function () {
                this.saveStatus(name);
            }.bind(this);
        }
        else if (!setValue) {
            window.onbeforeunload = null;
        }
    }
    /**
     * 將底圖資訊儲存到localStorage
     * @param {string} name - 儲存的名稱。
     */
    saveBaseLayerStatus(name) {
        let value = {};
        if (this.baseLayer_) {
            value.b = this.baseLayer_.title; //儲存底圖資訊
        } else {
            value.b = null;
        }

        value = JSON.stringify(value);
        window.localStorage.setItem(name, value); //儲存到localStorage中
    }
    loadBaseLayerStatus(name) {
        let value = window.localStorage.getItem(name); //儲存到localStorage中
        if (!value)
            return;
        value = JSON.parse(value);
        if (value.b) {
            let layer = this.findLayer_(this.baseLayerList_, value.b, { layerType: LayerType.BASE, findLayerType: FindLayerType.TITLE });
            if (layer === null)
                console.warn("找不到底圖(\"" + value.b + "\"，請確定是否有更動過底圖名稱");
            else {
                layer.openLayer();
            }
        }
    }
    /**
     * 將圖臺資訊儲存到localStorage
     * @param {bool} associateConfig - 是否要關聯config，預設為true；關聯格式保存圖層識別資料並由已初始化的圖層清單還原，未關聯格式沿用既有詳細資料格式。
     * @param {string} name - 儲存的名稱。
     */
    saveStatus(name, associateConfig) {
        associateConfig = associateConfig | true;

        let value = {};
        value.a = associateConfig;
        //儲存camera資訊
        let camera = this.terrainView_.camera;
        value.c = { p: { x: camera.pos.x, y: camera.pos.y, z: camera.pos.z }, v: { x: camera.v.x, y: camera.v.y, z: camera.v.z }, u: { x: camera.up.x, y: camera.up.y, z: camera.up.z } };

        if (associateConfig) {
            value.v = 2;
            if (this.baseLayer_ !== null)
                value.b = this.baseLayer_.title; //儲存底圖資訊

            else
                value.b = null;
            value.l = []; //儲存圖層資訊
            for (let i = 0; i < this.openedLayers_.length; i++) {
                if (this.openedLayers_[i].pow)
                    continue; //不存這種
                if (!this.additionalLayers_.includes(this.openedLayers_[i]))
                    value.l.push({
                        layerName: this.openedLayers_[i].layerName,
                        id: this.openedLayers_[i].id,
                        url: this.openedLayers_[i].url ?? this.openedLayers_[i].resourceUrl,
                        guid: this.openedLayers_[i].layerInfo?.Guid,
                        layerType: this.openedLayers_[i].layerType,
                        title: this.openedLayers_[i].title
                    });
            }
        }
        else {
            if (this.baseLayer_ !== null)
                value.b = { i: this.baseLayer_.id, u: this.baseLayer_.url, un: this.baseLayer_.username, p: this.baseLayer_.password }; //儲存底圖資訊

            else
                value.b = null;
            value.l = []; //儲存圖層資訊
            for (let i = 0; i < this.openedLayers_.length; i++) {
                if (this.openedLayers_[i].pow)
                    continue; //不存這種
                if (this.openedLayers_[i].layerType === layerType.OVERLAY)
                    value.l.push({ t: this.openedLayers_[i].layerType, i: this.openedLayers_[i].id, u: this.openedLayers_[i].url, un: this.openedLayers_[i].username, p: this.openedLayers_[i].password });

                else
                    value.l.push({ t: this.openedLayers_[i].layerType, n: this.openedLayers_[i].layerName, ip: this.openedLayers_[i].ip, p: this.openedLayers_[i].port });
            }
        }

        value = JSON.stringify(value);
        window.localStorage.setItem(name, value); //儲存到localStorage中
    }
    /**
     * 讀取儲存在localStorage的圖臺資訊並且設定到圖臺上
     * @param {string} name - 儲存的名稱。
     * @return {object}
     */
    loadStatus(name, setting) {
        if (name === undefined)
            name = "PGDefault";

        let url = window.location;
        if (url.search !== "") {
            //如果有跳轉需求則優先處理
            this.ReadAPILink(url, setting);
            return;
        }
        let value = window.localStorage.getItem(name); //儲存到localStorage中
        if (!value)
            return;
        value = JSON.parse(value);
        if (!setting)
            setting = {};

        let hasData = false;
        if (this.terrainView_.isOpen()) {
            if (value.a) {
                //讀取baselayer
                if (value.b !== null) {
                    let layer = this.findLayer_(this.baseLayerList_, value.b, { layerType: LayerType.BASE, findLayerType: FindLayerType.TITLE });
                    if (layer === null)
                        console.warn("找不到底圖\"" + value.b + "\"，請確定是否有更動過底圖名稱");
                    else {
                        hasData = true;
                        layer.openLayer();
                    }
                }
                //讀取圖層
                if (value.v !== undefined && value.v !== 2) {
                    console.warn("略過圖層狀態還原：不支援的狀態版本。", value.v);
                }
                else if (!Array.isArray(value.l)) {
                    console.warn("略過圖層狀態還原：圖層紀錄必須是陣列。");
                }
                else {
                    for (let i = 0; i < value.l.length; i++) {
                        let layer = this.resolveLayerStatus_(value.l[i], value.v);
                        if (layer !== null) {
                            hasData = true;
                            layer.openLayer(undefined/**callback */, {isLoadStatus: true});
                        }
                    }
                }
            }
            else {
                //讀取baselayer
                if (value.b) {
                    let settings = {};
                    if (value.b.un && value.b.p)
                        settings = { username: value.b.un, password: value.b.p };
                    if (value.b.u && value.b.i) {
                        hasData = true;
                        settings.url = value.b.u;
                        settings.identifier = value.b.i;
                        let baseLayer = this.getBaseLayerByID_(settings.identifier);
                        baseLayer.openLayer();
                        //this.terrainView_.setBaseLayer(settings);
                    }
                }
                //讀取圖層
                if (value.l instanceof Array) {
                    for (let i = 0; i < value.l.legnth; i++) {
                        if (value.l[i].t === LayerType.OVERLAY_WMTS) {
                            let settings = {};
                            if (value.l[i].u && value.l[i].i && value.l[i].n) {
                                settings.url = value.l[i].u;
                                settings.identifier = value.l[i].i;
                                settings.layername = value.l[i].n;
                            }
                            if (value.l[i].o)
                                settings.opacity = value.l[i].o;
                            if (value.l[i].un && value.l[i].p) {
                                settings.username = value.l[i].un;
                                settings.password = value.l[i].p;
                            }

                            this.terrainView_.addTerrainWMTSOverlay(settings, function (result) {
                                if (result.success)
                                    hasData = true;

                                else
                                    console.warn("開啟overlay失敗(\"" + result.layername + "\"");
                            });
                        }
                        else {
                            if (value.l[i].i && value.l[i].p && value.l[i].n) {
                                if (value.l[i].t === LayerType.MODELSET) {
                                    this.terrainView_.addModelSetLayer(value.l[i].i, value.l[i].p, value.l[i].n, function (result) {
                                        if (!result.success)
                                            console.warn("開啟modelset layer失敗(\"" + result.layername + "\"");
                                    }, { urlTemplate: TERRAIN_SERVER.PROXYURL + "{URL}" });
                                }
                            }
                            /*其他圖層*/
                        }
                    }
                }
            }

            //讀取camera位置
            if (value.c !== undefined) {
                if (value.c.p !== undefined && value.c.v !== undefined && value.c.u !== undefined) {
                    hasData = true;
                    let camera = new ov.Camera(value.c.p, value.c.v, value.c.u);
                    if (setting.jump === undefined)
                        setting.jump = true;

                    if (DebugMode)
                        setting.jump = false;
                    this.terrainView_.gotoCamera(camera, setting.jump);
                }
            }
        }
        else {
            return { success: false, errorMessage: "請先開啟地形後再使用loadStatus，否則存取時請將associateConfig設為false。" };
        }
        return hasData;
    }

    /**
     * 根據APILink進行相關讀取與判定
     */
    //圖台初始化前就會檢查一次，所以這邊只要將先前處理好的字串資料提取出來即可
    async ReadAPILink() {
        const mapMenu = window.LAYER_DEFAULT_MAP_MENU;
        let CountyDataList = [];

        let urlData;

        try {
            // 取得 API 參數（保證完成才往下）
            const res = await $.ajax({
                url: "API/ParamAPIString.aspx" + window.location.search,
                method: "GET",
                dataType: "json",
                cache: false
            });

            console.log("ParamAPIString response:", res);

            // 相容兩種回傳格式
            if (res && res.Result === "success" && res.Data) {
                urlData = res.Data;
            } else if (res && typeof res.Azimuth !== "undefined") {
                urlData = res;
            } else {
                console.error("Direct API params error:", res);
                return;
            }

            // 防呆（保證基本欄位存在）
            urlData.Azimuth = Number(urlData.Azimuth) || 0;
            urlData.Polar = Number(urlData.Polar) || 0;
            urlData.Height = Number(urlData.Height) || 500;
            urlData.LayerID = urlData.LayerID || [];
            urlData.LayerTransparency = urlData.LayerTransparency || [];

        } catch (err) {
            console.error("讀取 ParamAPIString 失敗:", err);
            return;
        }

        /* =========================
         * 先轉方位角
         * ========================= */
        await new Promise((resolve) => {
            this.terrainView_.facing(
                urlData.Azimuth,
                urlData.Polar,
                undefined,
                undefined,
                () => resolve()
            );
        });

        /* =========================
         * 再做座標定位
         * ========================= */
        this.terrainView_.goto(
            new GeoPoint(urlData.CoordinateX, urlData.CoordinateY),
            urlData.Height,
            urlData.CoordinateSystem
        );

        /* =========================
         * 開啟圖層 + 設透明度
         * ========================= */
        urlData.LayerID.forEach((layerID, i) => {
            const Layer = mapMenu.find(m => m.Guid === layerID);
            if (!Layer) return;

            const LayerTitle = Layer.TITLE;
            const targetlayer = this.findLayer_(
                this.layerList_,
                LayerTitle,
                { findLayerType: FindLayerType.TITLE }
            );

            if (!targetlayer) return;

            targetlayer.openLayer();

            const opacity = 1 - ((urlData.LayerTransparency[i] || 0) / 100);

            // 二維圖層
            if (targetlayer.layerType === 2) {
                if (targetlayer.handle && targetlayer.handle.opacity !== undefined) {
                    targetlayer.handle.opacity = opacity;

                    const slide = document.getElementById("slide-" + targetlayer.handle.layername);
                    if (slide) {
                        slide.value = urlData.LayerTransparency[i] || 0;
                        slide.dispatchEvent(new Event("input", { bubbles: true }));
                    }
                }
            }
            // 三維圖層
            else {
                const layer = this.terrainView_.findLayer(targetlayer.layerName);
                layer?.setOpacity?.(opacity);
            }

            CountyDataList.push({
                LayerGuid: layerID,
                LayerTag: null
            });
        });

        /* =========================
         * 寫入 API Analytics
         * ========================= */
        const analyticsData = {
            APIType: 0,
            Link: window.location.href,
            Time: new Date().toISOString(),
            Params: JSON.stringify(urlData),
            County: CountyDataList
        };

        $.ajax({
            url: window.URL_SET.SYSTEM_MANAGER_URL + "API/Public/APIAnalytics.aspx",
            method: "POST",
            contentType: "application/json",
            data: JSON.stringify({
                Method: "SaveAnalyticsData",
                Params: { Data: analyticsData }
            })
        });
    }


    /**
     * 產製一個帶有圖臺資訊的分享連結。
     * @param {bool} associateConfig - 是否要關聯config，預設為true，只會存入圖層對應title，因此讀取時若使用已改變的config或是尚未初始化圖層清單則可能不會作用；若設為false則會存入所有圖層的詳細資訊(url, id...等)，因此之後就算不初始化圖層清單也可以讀入圖層。
     * @return {string} 回傳產生出來的連結。
     */
    createShareLink(associateConfig) {
        associateConfig = associateConfig !== false;

        let url = window.location.origin + window.location.pathname;

        let status = {};
        status.a = associateConfig;

        // 儲存視角pos v up
        status.c = (() => {
            let cam = this.terrainView_.camera;
            return {
                p: (() => {
                    let { x, y, z } = cam.pos;
                    return { x, y, z };
                })(),
                v: (() => {
                    let { x, y, z } = cam.v;
                    return { x, y, z };
                })(),
                u: (() => {
                    let { x, y, z } = cam.up;
                    return { x, y, z };
                })(),
            };
        })();

        // 儲存圖層
        if (associateConfig) {
            if (this.baseLayer_ !== null) {
                status.b = this.baseLayer_.title; //儲存底圖資訊
            } else {
                //目前baseLayer_為null則儲存DEFAULT底圖
                let defaultBaseLayer;
                this.getAllBaseLayer_().forEach((layer) => {
                    if (layer.layerInfo.DEFAULT) {
                        defaultBaseLayer = layer;
                    }
                });
                status.b = defaultBaseLayer.title; //儲存底圖資訊
            }
            status.l = []; //儲存圖層資訊
            for (let i = 0; i < this.openedLayers_.length; i++) {
                if (this.openedLayers_[i].pow)
                    continue; //不分享這種
                if (!this.additionalLayers_.includes(this.openedLayers_[i])) {
                    if (this.openedLayers_[i].layerName !== undefined) {
                        status.l.push(this.openedLayers_[i].layerName);
                    } else if (this.openedLayers_[i].id !== undefined) {
                        status.l.push(this.openedLayers_[i].id);
                    } else {
                        //因為title可以有斜線，不使用title分享
                        console.warn(this.openedLayers_[i].title + "需要LAYERNAME或ID才能正確分享");
                    }
                }
            }
        }
        else {
            if (this.baseLayer_ !== null) {
                status.b = { i: this.baseLayer_.id, u: this.baseLayer_.url, un: this.baseLayer_.username, p: this.baseLayer_.password }; //儲存底圖資訊
            } else {
                //目前baseLayer_為null則儲存DEFAULT底圖
                let defaultBaseLayer;
                this.getAllBaseLayer_().forEach((layer) => {
                    if (layer.layerInfo.DEFAULT) {
                        defaultBaseLayer = layer;
                    }
                });
                status.b = { i: defaultBaseLayer.id, u: defaultBaseLayer.url, un: defaultBaseLayer.username, p: defaultBaseLayer.password }; //儲存底圖資訊;
            }
            status.l = []; //儲存圖層資訊
            for (let i = 0; i < this.openedLayers_.length; i++) {
                if (this.openedLayers_[i].pow)
                    continue; //不分享這種
                if (this.openedLayers_[i].layerType === layerType.OVERLAY_WMTS)
                    status.l.push({ t: this.openedLayers_[i].layerType, i: this.openedLayers_[i].id, u: this.openedLayers_[i].url, un: this.openedLayers_[i].username, p: this.openedLayers_[i].password });

                else
                    status.l.push({ t: this.openedLayers_[i].layerType, n: this.openedLayers_[i].layerName, i: this.openedLayers_[i].ip, p: this.openedLayers_[i].port });
            }
        }

        url += "?" + JSON.stringify(status);
        return url;
    }
    /**
     * 讀取並載入分享連結，若有關連config則須由同一個圖臺產出。
     * @param {obj} url - 要讀入的圖層內容。
     * @param {bool} setting.loadCamera - 要讀入的圖層內容。
     * @param {bool} setting.loadBaseLayer - 要讀入的圖層內容。
     * @param {bool} setting.loadLayers - 要讀入的圖層內容。
     * @return {string} 是否有工讀取，若連結後面沒有掛參數也算失敗。
     */
    loadFromShareLink(url, setting) {
        if (setting === undefined)
            setting = {};

        if (setting.loadCamera === undefined)
            setting.loadCamera = true;
        if (setting.loadBaseLayer === undefined)
            setting.loadBaseLayer = true;
        if (setting.loadLayers === undefined)
            setting.loadLayers = true;

        if (url.includes("?")) {
            url = url.split("?")[1];
        }
        let value;

        let match;
        let pl = /\+/g; // Regex for replacing addition symbol with a space
        let search = /([^&=]+)=?([^&]*)/g;
        let decode = function (s) { return decodeURIComponent(url.replace(pl, " ")); };
        let query = window.location.search.substring(1);

        try {
            while (match = search.exec(query))
                value = JSON.parse(decode(match[1]));
        }
        catch (e) {
            return false;
        }


        if (!value)
            return false;

        let hasData = false;
        if (this.terrainView_.isOpen()) {
            if (value.a) {
                //讀取baselayer
                if (value.b !== null) {
                    let layer = this.findLayer_(this.baseLayerList_, value.b, { layerType: LayerType.BASE, findLayerType: FindLayerType.TITLE });
                    if (layer === null)
                        console.warn("找不到底圖(\"" + value.b + "\"，請確定是否有更動過底圖名稱");
                    else {
                        hasData = true;
                        layer.openLayer();
                    }
                }
                //讀取圖層
                for (let i = 0; i < value.l.length; i++) {
                    let layer = this.findLayer_(this.layerList_, value.l[i], { findLayerType: FindLayerType.ID });
                    if (layer !== null) {
                        hasData = true;
                        layer.openLayer();
                        continue;
                    }
                    layer = this.findLayer_(this.layerList_, value.l[i], { findLayerType: FindLayerType.LAYERNAME });
                    if (layer !== null) {
                        hasData = true;
                        layer.openLayer();
                        continue;
                    }
                    console.warn("找不到圖層(\"" + value.l[i] + "\"，請確定是否有更動過圖層名稱");
                }
            }
            else {
                //讀取baselayer
                if (value.b) {
                    let setting = null;
                    if (value.b.un && value.b.p)
                        setting = { username: value.b.un, password: value.b.p };
                    if (value.b.u && value.b.i) {
                        hasData = true;
                        setting.url = value.b.u;
                        setting.identifier = value.b.i;
                        let baseLayer = this.getBaseLayerByID_(settings.identifier);
                        baseLayer.openLayer();
                        //this.terrainView_.setBaseLayer(setting);
                    }
                }
                //讀取圖層
                if (value.l instanceof Array) {
                    for (let i = 0; i < value.l.legnth; i++) {
                        if (value.l[i].t === LayerType.OVERLAY_WMTS) {
                            let settings = {};
                            if (value.l[i].u && value.l[i].i && value.l[i].n) {
                                settings.url = value.l[i].u;
                                settings.identifier = value.l[i].i;
                                settings.layername = value.l[i].n;
                            }
                            if (value.l[i].o)
                                settings.opacity = value.l[i].o;
                            if (value.l[i].un && value.l[i].p) {
                                settings.username = value.l[i].un;
                                settings.password = value.l[i].p;
                            }

                            this.terrainView_.addTerrainWMTSOverlay(settings, function (result) {
                                if (result.success)
                                    hasData = true;

                                else
                                    console.warn("開啟overlay失敗(\"" + result.layername + "\"");
                            });
                        }
                        else {
                            if (value.l[i].i && value.l[i].p && value.l[i].n) {
                                if (value.l[i].t === LayerType.MODELSET) {
                                    this.terrainView_.addModelSetLayer(value.l[i].i, value.l[i].p, value.l[i].n, function (result) {
                                        if (!result.success)
                                            console.warn("開啟modelset layer失敗(\"" + result.layername + "\"");
                                    }, { urlTemplate: TERRAIN_SERVER.PROXYURL + "{URL}" });
                                }
                            }
                            /*其他圖層*/
                        }
                    }
                }
            }

            //讀取camera位置
            if (value.c !== undefined) {
                if (value.c.p !== undefined && value.c.v !== undefined && value.c.u !== undefined) {
                    hasData = true;
                    let camera = new ov.Camera(value.c.p, value.c.v, value.c.u);
                    if (setting.jump === undefined)
                        setting.jump = true;
                    this.terrainView_.gotoCamera(camera, setting.jump);
                }
            }
        }
        else {
            console.warn("請先開啟地形後再使用loadFromShareLink。");
        }
        return hasData;
    }
    /**
     * 讀取跳轉連結。
     * @param {obj} url - 要讀入的圖層內容。
     * @return {string} 是否有工讀取，若連結後面沒有掛參數也算失敗。
     */
    loadRedirectLink(url, setting) {
        if (setting === undefined)
            setting = {};

        let n = undefined;
        let e = undefined;
        let s = undefined;
        let w = undefined;

        let url_string = new URL(url);
        if (url_string.searchParams.has("lu") && url_string.searchParams.has("ru") && url_string.searchParams.has("rd") && url_string.searchParams.has("ld")) {
            let lustring = url_string.searchParams.get("lu");
            var luxy = lustring.split(",");
            var lux = parseFloat(luxy[0]);
            var luy = parseFloat(luxy[1]);
            let rustring = url_string.searchParams.get("ru");
            var ruxy = rustring.split(",");
            var rux = parseFloat(ruxy[0]);
            var ruy = parseFloat(ruxy[1]);
            let rdstring = url_string.searchParams.get("rd");
            var rdxy = rdstring.split(",");
            var rdx = parseFloat(rdxy[0]);
            var rdy = parseFloat(rdxy[1]);
            let ldstring = url_string.searchParams.get("ld");
            var ldxy = ldstring.split(",");
            var ldx = parseFloat(ldxy[0]);
            var ldy = parseFloat(ldxy[1]);

            n = (lux + ldx) / 2.0;
            e = (luy + ldy) / 2.0;
            s = (rux + rdx) / 2.0;
            w = (ruy + rdy) / 2.0;

            if (lux >= 100) {
                e = (lux + ldx) / 2.0;
                n = (luy + ldy) / 2.0;
                w = (rux + rdx) / 2.0;
                s = (ruy + rdy) / 2.0;
            }
        }
        else {
            if (url.includes("?")) {
                url = url.split("?")[1];
            }
            let value;

            let match;
            let pl = /\+/g; // Regex for replacing addition symbol with a space
            let search = /([^&=]+)=?([^&]*)/g;
            let decode = function (s) { return decodeURIComponent(url.replace(pl, " ")); };
            let query = window.location.search.substring(1);

            try {
                while (match = search.exec(query))
                    value = JSON.parse(decode(match[1]));
            }
            catch (e) {
                return false;
            }

            if (!value)
                return false;

            n = value.b.n;
            e = value.b.e;
            s = value.b.s;
            w = value.b.w;
        }


        let hasData = false;
        if (this.terrainView_.isOpen()) {
            let vvector = new GeoPoint(0, 0, -1); //向下觀看
            let upvector = new GeoPoint(0, 1, 0); //指向正北

            //讀取範圍
            if (n !== undefined && e !== undefined && s !== undefined && w !== undefined) {
                hasData = true;
                //計算高度
                let halfhorizontalview = this.terrainView_.getFov() / 2;
                let leftmiddle = new GeoPoint(e, n);
                let rightmiddle = new GeoPoint(w, s);
                var epsgengine = GetEPSGEngine();
                epsgengine.Transfer(4326, 3825, leftmiddle);
                epsgengine.Transfer(4326, 3825, rightmiddle);
                let halfwidth = leftmiddle.Distance(rightmiddle) / 2;
                //計算上的觀看高度
                let viewheight = halfwidth / Math.tan(Math.PI / 180 * halfhorizontalview);
                let lon = (e + w) / 2;
                let lat = (n + s) / 2;
                let centerpoint = { x: lon, y: lat, z: viewheight };
                //實際上要觀看的高度
                let terrainheight = this.terrainView_.getAbsHeight(centerpoint, this.terrainView_.terrainEpsg);
                centerpoint.z += terrainheight;
                //計算up的方向
                let rotateangle = 0;
                let tmpretleft = 0;
                if (w == e) {
                    if (s > n) {
                        rotateangle = 90; //180;
                    }
                    else {
                        rotateangle = 270; //0;
                    }
                }
                else if (s == n) {
                    if (w > e) {
                        rotateangle = 0; //270;定義是左大右小
                    }
                    else {
                        rotateangle = 180; //90;
                    }
                }
                else {
                    let rightwestvector = new GeoPoint(1, 0);
                    let rightpoint = new GeoPoint(w, s);
                    let rightvector = rightpoint.Sub(centerpoint).Normalize();
                    let crosswest = rightwestvector.x * rightvector.y - rightwestvector.y * rightvector.x;
                    let dotwest = GeoUtility.DotProduct(rightwestvector, rightvector);
                    rotateangle = (Math.acos(dotwest) / Math.PI * 180);
                    //大於 0 時，逆時針順序
                    //小於 0 時，順時針順序
                    if (crosswest < 0) {
                        rotateangle = rotateangle * -1;
                    }
                }
                upvector.Rotate(rotateangle, vvector);
                //設定攝影機資訊
                let camera = new ov.Camera(centerpoint, vvector, upvector);
                if (setting.jump === undefined)
                    setting.jump = true;
                this.terrainView_.gotoCamera(camera, setting.jump);
            }
        }
        else {
            console.warn("請先開啟地形後再使用loadFromRedirectLink。");
        }
        return hasData;
    }
    //informationStored_ 是否要儲存到LayerModel.information中
    //LayerController.prototype.setLayerInformationFuntion = function (informationGetter, informationStored) {
    //    this.getLayerInfotmation_ = informationGetter;
    //    if (informationStored !== undefined)
    //        this.informationStored_ = informationStored;
    //}
    addLayerGroup(setting) {
    }
    addSingleTileOverlay(setting) {
        let layerInfo = {};
        layerInfo.TYPE = LayerType.OVERLAY_SINGLETILE;
        layerInfo.TITLE = setting.layername;
        layerInfo.URL = setting.url;
        layerInfo.BOUNDARY = setting.boundary;
        layerInfo.OPACITY = setting.opacity ? setting.opacity : 1;
        layerInfo.SHOW = setting.show ? setting.show : true;
        layerInfo.TITLE_EN = setting.layername_en;
        layerInfo.RemoveEntity = setting.RemoveEntity;
        layerInfo.onTerrain = setting.onTerrain;

        let layer = new SingleTileOverlayModel(layerInfo, this);
        layer.openLayer(function (result, layerHandle) {
            if (result)
                this.additionalLayers_.push(layer);
            setting.callback && setting.callback(result, layer);
        }.bind(this));
    }
    addI3SLayer(setting) {
        let layerInfo = {};
        layerInfo.LAYERNAME = setting.layername;
        layerInfo.TYPE = LayerType.I3S;
        layerInfo.TITLE = setting.title;
        layerInfo.URL = setting.url;
        layerInfo.URL_TEMPLATE = setting.urltemplate;

        let layer = new I3SLayerModel(layerInfo, this);
        layer.openLayer(function (result, layerHandle) {
            if (result) {
                this.additionalLayers_.push(layer);
                if (layer.title === undefined)
                    layer.title = layerHandle.name;
            }
            setting.callback && setting.callback(result, layer);
        }.bind(this));

        return layer;
    }
    add3DTilesLayer(setting) {
        let layerInfo = {};
        layerInfo.LAYERNAME = setting.layername;
        layerInfo.TYPE = LayerType.TILES3D;
        layerInfo.TITLE = setting.title;
        layerInfo.URL = setting.url;
        layerInfo.URL_TEMPLATE = setting.urltemplate;

        let layer = new Tiles3DLayerModel(layerInfo, this);
        layer.openLayer(function (result, layerHandle) {
            if (result) {
                this.additionalLayers_.push(layer);
                if (layer.title === undefined)
                    layer.title = layerHandle.name;
            }
            setting.callback && setting.callback(result, layer);
        }.bind(this));

        return layer;
    }
    addTerrainWMTSOverlayForFastInterfacing(setting) {
        let layerInfo = {};
        layerInfo.TYPE = LayerType.OVERLAY_WMTS;
        layerInfo.URL = setting.url;
        layerInfo.TITLE = setting.title;
        layerInfo.ID = setting.layerName;
        // layerInfo.URL_TEMPLATE = window.URL_SET.TEMPLATE;
        // TODO: 目前 oview代理 wmts 有問題，先使用 {URL} 預設直接介接不過代理，後續更換成上面的連結
        layerInfo.URL_TEMPLATE = "{URL}";

        let layer = new OverlayWMTSModel(layerInfo, this);
        layer.openLayer((result, layerHandle) => {
            if (result) {
                this.additionalLayers_.push(layer);
                if (layer.title === undefined)
                    layer.title = layerHandle.name;
            }
            setting.callback && setting.callback(result, layer);
        });
    }
    addLayerController(terrainView) {
        let layerController = new LayerController(terrainView);
        this.subControllers_.push(layerController);
        return layerController;
    }
    removeLayerController(terrainView) {
        let index = this.subControllers_.indexOf(terrainView);
        this.subControllers_[index] = null;
        this.subControllers_.splice(index, 1);
    }
    searchBySQL(parameter) {
        let data = {};
        if (parameter.layerName === undefined || parameter.sql === undefined) {
            console.warn("layerName & sql are required");
            parameter.callback && parameter.callback({ success: false, errorMessage: "layerName & sql are required" });
            return;
        }
        data.LayerName = parameter.layerName;
        data.SQL = parameter.sql;
        if (parameter.beginIndex)
            data.BeginIndex = parameter.beginIndex;
        if (parameter.endIndex)
            data.EndIndex = parameter.endIndex;

        let url = TERRAIN_SERVER.PROXYURL + "/docmd?cmd=LayerSearchBySQL";
        HttpRequest.sendRequest({
            url: url,
            data: JSON.stringify(data),
            success: function (result) {
                parameter.callback && parameter.callback(JSON.parse(result.responseText));
            },
            error: function (code) {
                console.warn("請求失敗(" + url + ") code：" + code);
                parameter.callback && parameter.callback({ success: false, code: code });
            }
        });
    }
    searchByDistance(parameter) {
        let data = {};
        if (parameter.layerName === undefined || parameter.sql === undefined || parameter.geometry === undefined) {
            console.warn("layerName & sql & geometry are required");
            parameter.callback && parameter.callback({ success: false, errorMessage: "layerName & sql & geometry are required" });
            return;
        }
        data.LayerName = parameter.layerName;
        data.SQL = parameter.sql;
        if (parameter.beginIndex)
            data.BeginIndex = parameter.beginIndex;
        if (parameter.endIndex)
            data.EndIndex = parameter.endIndex;
        if (parameter.distance)
            data.Distance = parameter.distance;

        else
            data.Distance = 0;
        if (parameter.epsg)
            data.EPSG = parameter.epsg;

        else
            data.EPSG = 4326;

        if (parameter.geometry instanceof Object)
            data.Geo = parameter.geometry.ToGeoJSON();

        else
            data.Geo = parameter.geometry;

        let url = TERRAIN_SERVER.PROXYURL + "/docmd?cmd=LayerSearchByDistance";
        HttpRequest.sendRequest({
            url: url,
            data: JSON.stringify(data),
            success: function (result) {
                parameter.callback && parameter.callback(JSON.parse(result.responseText));
            },
            error: function (code) {
                console.warn("請求失敗(" + url + ") code：" + code);
                parameter.callback && parameter.callback({ success: false, code: code });
            }
        });
    }
    openLayer(layername, layerType) {
        let layer;
        if (layerType === undefined)
            layer = this.findLayer(layername);

        else
            layer = this.findLayer(layername, layerType);

        if (layer !== null) {
            if (!layer.isOpen)
                layer.openLayer();
            return true;
        }
        else {
            return false;
            //console.warn("can't find layer " + title);
        }
    }
    removeLayer(layername, parameter) {
        if (parameter === undefined)
            parameter = {};
        if (layername instanceof ov.Layer) {
            parameter.findLayerType = FindLayerType.HANDLE;
            //this.terrainView_.removeLayer(layername);
            //return true;
        }
        let layer;
        layer = this.findLayer(layername, parameter);

        if (layer !== null) {
            if (layer.isOpen)
                layer.removeLayer();
            return true;
        }
        else {
            //console.warn("can't find layer " + title);
            return false;
        }
    }
    updateHideMode() {
        this.openedLayers_.forEach(layer => {
            if (layer.handle) { 
                layer.setMode(this.selectMode);
            } else { //layergroupmodel之類的沒有handle的話去下層找
                layer.layers.forEach(l => {
                    l.setMode(this.selectMode);
                });
            }
        });
    }
    setHideMode(SELECT_MODE) {
        this.selectMode = SELECT_MODE;
        this.updateHideMode();
    }
}

export { LayerController };