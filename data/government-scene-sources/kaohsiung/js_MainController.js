import { APIServiceController } from "./Controller/APIServiceController.js";
import { FilterResultExportController } from "./Controller/FilterResultExportController.js";
import { LayerController } from "./Controller/LayerController.js";
import { RightClickSearchController } from "./Controller/RightClickSearchController.js";
import { TerrainFunctionController } from "./Controller/TerrainFunctionController.js";
import { languageSelector } from "./LanguageSelector.js";
import { MenuController } from "./MenuController.js";

/**
 * 功能主控
 * @constructor
 */
const MarkMode = { None: 0, CustomMark: 1, AnalysisMark: 2 };

var MainController = function (id) {
    MessageBox.setDefaultPosition({ left: "20px", bottom: "37px" });    //設定訊息出現位置
    MessageBox.setDefaultAnimationType(MessageBox.AnimationType.SLIDE_FADE_LEFT);   //設定訊息出現動畫

    document.body.addEventListener("mousedown", function (e) { if (e.which == 2) { e.preventDefault() } });//防止google版本更新後出現的操作功能問題

    document.getElementById('map-loading-indicator').style.display = 'none'; // 隱藏 圖臺載入中 動畫
    UIEvent.ToggleLoadingBox(true, false);

    //透明的初始化圖片
    let webglImage = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAACXBIWXMAAAsSAAALEgHS3X78AAAADUlEQVQImWP4//8/AwAI/AL+hc2rNAAAAABJRU5ErkJggg==";

    this.terrainView_ = new ov.TerrainView(id, { webglImage: webglImage });
    //this.TerrainView.throughSurface = !1;
    CglTF.EnablePbrRendering = false; //因為會造成3DTiles圖層顏色變暗，預設先關閉金屬渲染

    let entranceCount = sessionStorage["Entrance_Today_Count"];
    if (entranceCount) {
        TERRAIN_SERVER.PROXYURL = TERRAIN_SERVER.PROXYURL_LIST[entranceCount % TERRAIN_SERVER.PROXYURL_LIST.length];
        URL_SET.EDIT_SERVER = URL_SET.EDIT_SERVER_LIST[entranceCount % URL_SET.EDIT_SERVER_LIST.length];
    }

    this.terrainView_.openTerrain(//TERRAIN_SERVER.IP, TERRAIN_SERVER.PORT, TERRAIN_SERVER.NAME,
        {
            //url: TERRAIN_SERVER.PROXYURL,           
            url: "",
            urlTemplate: TERRAIN_SERVER.PROXYURL + "{URL}",
            identifier: TERRAIN_SERVER.NAME,
            callback:
                ()=> {
                    if (!this.terrainView_.isOpen()) {
                        IsInGISBlackList(function (result) {
                            if (result.success && result.IsInGISBlackList) {
                                alert("您的使用本平臺過於頻繁，連線流量超出系統容許上限值，已暫時被封鎖，24小時後才能再次使用本圖臺，造成不便敬請見諒。\n如您的操作屬正常瀏覽且有立即解除封鎖之需求，或有大量瀏覽圖資的需求，可洽國土測繪中心解除封鎖或申請系統流量白名單，感謝您的配合!\n聯絡窗口: 04 - 22522966分機307");
                            }
                            else {
                                alert("系統正在維護中，請稍後再嘗試連線");
                            }
                        });
                        //當開啟地形失敗時，終止初始化                        
                        return;
                    }

                    //偷藏當前的高程名稱，不好之後須改掉
                    this.terrainView_.terrainIdentifier_ = TERRAIN_SERVER.NAME;
                    this.layerController = new LayerController(this.terrainView_);
                    this.terrainFunctionController = new TerrainFunctionController(this.terrainView_);
                    this.terrainFunctionController.enableLight = false; //預設關閉光照(全日照)
                    this.apiServiceController = new APIServiceController();
                    this.menuController = new MenuController(this);     //必須在LayerController之後(因為LayerPanel)
                    
                    this.layerController.saveStatusOnClose(true, "NLSC3DMap");
                    this.layerController.init();
                    if (!this.layerController.loadRedirectLink(window.location.href, { jump: true })) {
                        if (!this.layerController.loadFromShareLink(window.location.href, { jump: true })) {
                            if (!this.layerController.loadStatus("NLSC3DMap", { jump: true })) {
                                this.terrainFunctionController.goto({ position: CENTER_POINT, jump: false });  //若都沒有移動到初始位置
                            }
                        }
                    }
                    else {
                        this.layerController.saveStatusOnClose(false, "");  //若是跳轉來的就不要儲存圖臺資訊
                    }

                    this.terrainFunctionController.enableCtrlMoveMode(true);    //開啟ctrl+滑鼠(panel模式)
                    this.terrainView_.moveFunSetting({ smoothZoom: true/*, autoPanFactor:0.7*/});
                    UIEvent.ToggleLoadingBox(false);
                    //3D地球設定
                    this.terrainView_.atmophereRatio = 0.7;
                    this.terrainView_.earthRatio = 0.5;
                    //禁止穿越地表
                    //this.terrainView_.throughSurface = false

                    ////設置光照
                    //var lp = new ov.LightProperty();
                    //lp.isAutoUpdateByDate = false;
                    //lp.azimuthAngle = 0
                    //lp.zenithAngle = 0
                    //lp.isAbs = true;
                    //lp.color = new ov.Color(255, 255, 255, 1);
                    //this.terrainView_.lightProperty = lp; todo
                    //this.terrainView_.enableLight = false;


                    //調整控制盤位置
                    this.terrainView_.panelSetting({ color: "#FFFFFF", offset: new GeoPoint(0, 60), posType: ov.POS_TYPE.RT });
                    //this.terrainView_._TerrainView.SimpleControlPanel.PosOffset = new GeoPoint(0, 60)
                    //this.terrainView_._TerrainView.FullControlPanel.PosOffset = new GeoPoint(0, 60)
                    //this.terrainView_._TerrainView.SimpleControlPanel.PanelColor = new ov.Color(255, 255, 255, 1)
                    //this.terrainView_._TerrainView.FullControlPanel.PanelColor = new ov.Color(255, 255, 255, 1)

                    let loadingCircle = document.createElement("div");
                    loadingCircle.classList.add("loading-image")
                    for (let i = 1; i <= 8; i++) {
                        let circle = document.createElement("div");
                        circle.classList.add("f_circleG");
                        circle.classList.add("frotateG_0" + i);
                        loadingCircle.appendChild(circle);
                    }
                    this.menuController.addLoadingElement(loadingCircle);
                    let loadingImage = document.createElement("img");
                    loadingImage.src = "image/icon/loading.gif";
                    this.menuController.addLoadingElement(loadingImage);

              
                    this.RightClickSearchController = new RightClickSearchController(this.terrainView_,this);
                    this.FilterResultExportController = new FilterResultExportController();
                                        
                    //--非物件初始化
                    //FuntionDescripModule.init();
                    AlertDialog.init();
                    AlertDialog.Show()

                    //window.onbeforeunload = function () { //會蓋掉LayerController的onbeforeunload
                        localStorage.removeItem("NLSC_LOGIN_ACCOUNT");
                    //};

                    


                }
        });//, null, { urlTemplate: TERRAIN_SERVER.PROXYURL + "{URL}" });
    
    languageSelector.subscribeWord(document.getElementsByTagName("title")[0],"head_title");
}


function IsInGISBlackList(callback) {
    let url = `${window.URL_SET.SYSTEM_MANAGER_URL}/API/analyz.aspx?request=IsInGISBlackList&query=true`;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let json = JSON.parse(result.responseText);
            callback && callback({ success: true, IsInGISBlackList: json.IsInGISBlackList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

function ControllPanelAutoColor(View3D) {
    function GetImgCallback(DomImgWithBase64) {
        var Domimg = DomImgWithBase64;
        var Canvas = document.createElement("canvas");
        Canvas.width = Domimg.width;
        Canvas.height = Domimg.height;
        var context = Canvas.getContext("2d");
        context.drawImage(Domimg, 0, 0);
        var WPercent10 = Canvas.width / 10;
        var HPercent10 = Canvas.height / 10;
        var Data = context.getImageData(8 * WPercent10, 0, WPercent10 * 2, HPercent10 * 2)
        var R = 0, G = 0, B = 0;
        var TotalPixil = Data.width * Data.height;
        for (let i = 0; i < Data.data.length; i += 4) {
            R += Data.data[i];
            G += Data.data[i + 1];
            B += Data.data[i + 2];
        }
        var AvgR = R / TotalPixil;
        var AvgG = G / TotalPixil;
        var AvgB = B / TotalPixil;
        //console.log(AvgR)
        //console.log(AvgG)
        //console.log(AvgG)
        var TAVG = (AvgR + AvgG + AvgB) / 3;
        if (TAVG > 127.5) {//自訂
            View3D._TerrainView.SimpleControlPanel.PanelColor = new ov.Color(51, 51, 51, 1)
            View3D._TerrainView.FullControlPanel.PanelColor = new ov.Color(51, 51, 51, 1)
        } else {
            View3D._TerrainView.SimpleControlPanel.PanelColor = new ov.Color(255, 255, 255, 1)
            View3D._TerrainView.FullControlPanel.PanelColor = new ov.Color(255, 255, 255, 1)
        }
    }
    View3D.getScreenSnap(GetImgCallback);
}
window.MainController = MainController;