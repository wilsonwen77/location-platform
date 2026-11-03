import { InitUrlConfig } from "./Config.js";
import { InitConfig } from "./Config.js";

document.oncontextmenu = function () { return false; };
var main = null;
var urlParams;
window.history.replaceState(null, null, window.location.href);
window.onload = function () {

    //初始化網址設定
    InitUrlConfig();

    InitConfig();

    window.main = new MainController("pg-view");
    document.onscroll = function () {
        document.documentElement.scrollTop = 0;
        document.documentElement.scrollLeft = 0;
    }
};