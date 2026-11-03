import { languageSelector, LANGUAGE_LIST } from "../LanguageSelector.js";

/**
 * @constructs LayerController
 * @param {Object} terrainView - terrainView物件。
 */
var APIServiceController = function () {

}
/**
 * 取得縣市清單
 * @param {function} callback - 取得縣市清單後的回呼。
 */
APIServiceController.prototype.getCountyList = function (callback) {
    HttpRequest.sendRequest({
        url: "https://api.nlsc.gov.tw/other/ListCounty",
        success: function (result) {
            let xml = result.responseXML;
            let counties = xml.getElementsByTagName("countyItem");
            let countyList = [];
            for (var i = 0; i < counties.length; i++) {
                if (!counties[i].children[0].childNodes[0] || !counties[i].children[1].childNodes[0])
                    continue;
                countyList.push({
                    countycode: counties[i].children[0].childNodes[0].nodeValue,  //第一個children是縣市代碼  
                    countyname: counties[i].children[1].childNodes[0].nodeValue     //第二個childeren是縣市名稱
                })
            }
            callback && callback({ success: true, result: countyList })
        },
        error: function (code) {
            console.warn("請求失敗(https://api.nlsc.gov.tw/other/ListCounty) code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

/**
 * 取得目標縣市的鄉鎮市區清單
 * @param {string} countyCode - 要取得鄉鎮市區清單的縣市代碼。
 * @param {function} callback - 取得鄉鎮市區清單後的回呼。
 */
APIServiceController.prototype.getTownList = function (countyCode, callback) {
    let url = "https://api.nlsc.gov.tw/other/ListTown1/" + countyCode;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let towns = xml.getElementsByTagName("townItem");
            let townList = [];
            for (var i = 0; i < towns.length; i++) {
                if (!towns[i].children[0].childNodes[0] || !towns[i].children[1].childNodes[0])
                    continue;
                townList.push({
                    //舊版的
                    //towncode: towns[i].children[0].childNodes[0].nodeValue,  //第一個children是鄉鎮市區代碼  
                    //townname: towns[i].children[1].childNodes[0].nodeValue     //第二個childeren是鄉鎮市區名稱
                    towncode: towns[i].children[1].childNodes[0].nodeValue,  //第二個children是鄉鎮市區代碼  
                    townname: towns[i].children[2].childNodes[0].nodeValue     //第三個childeren是鄉鎮市區名稱
                })
            }
            callback && callback({ success: true, result: townList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

/**
 * 取得目標鄉鎮市區的村里清單
 * @param {string} countyCode - 要取得村里清單的鄉鎮縣市代碼。
 * @param {string} townCode - 要取得村里清單的鄉鎮市區代碼。
 * @param {function} callback - 取得村里清單後的回呼。
 */
APIServiceController.prototype.getVillageList = function (countyCode, townCode, callback) {
    let url = "https://api.nlsc.gov.tw/other/ListVillage/" + countyCode + "/" + townCode;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let villages = xml.getElementsByTagName("village");
            let villageList = [];
            for (var i = 0; i < villages.length; i++) {
                if (!villages[i].children[0].childNodes[0] || !villages[i].children[1].childNodes[0])
                    continue;
                villageList.push({
                    villageId: villages[i].children[0].childNodes[0].nodeValue,  //第一個children是村里代碼
                    villageName: villages[i].children[1].childNodes[0].nodeValue    //第二個childeren是村里名稱
                });
            }
            callback && callback({ success: true, result: villageList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

/**
 * 取得目標鄉鎮市區的路名清單(需要權限)
 * @param {string} countyCode - 要取得路名清單的鄉鎮縣市代碼。
 * @param {string} townCode - 要取得路名清單的鄉鎮市區代碼。
 * @param {function} callback - 取得路名清單後的回呼。
 */
APIServiceController.prototype.getRoadList = function (countyCode, townCode, callback) {
    let url = "https://api.nlsc.gov.tw/idc/ListRoad/" + countyCode + "/" + townCode;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let roads = xml.getElementsByTagName("road");
            let roadList = [];
            for (var i = 0; i < roads.length; i++) {
                roadList.push(roads[i].children[0].childNodes[0].nodeValue) //路名
            }
            callback && callback({ success: true, result: roadList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
/**
 * 取得目標道路的巷弄清單(需要權限)
 * @param {string} countyCode - 要取得巷弄清單的鄉鎮縣市代碼。
 * @param {string} townCode - 要取得巷弄清單的鄉鎮市區代碼。
 * @param {string} roadName - 要取得巷弄清單的道路名稱。
 * @param {function} callback - 取得巷弄清單後的回呼。
 */
APIServiceController.prototype.getLaneAlleyList = function (countyCode, townCode, roadName, callback) {
    let url = "https://api.nlsc.gov.tw/idc/ListRoadLaneAlley/" + countyCode + "/" + townCode + "/" + roadName;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let laneAlleyItems = xml.getElementsByTagName("laneAlleyItem");
            let laneAlleyList = [];
            for (var i = 0; i < laneAlleyItems.length; i++) {
                let lane = laneAlleyItems[i].getElementsByTagName("lane")[0].childNodes[0].nodeValue;
                let alleyList = [];
                let alleys = laneAlleyItems[i].getElementsByTagName("alleys");
                for (let i = 0; i < alleys.length; i++) {
                    alleyList.push(alleys[i].childNodes[0].nodeValue);
                }
                laneAlleyList.push({ lane: lane, alleys: alleyList }); //巷弄清單
            }
            callback && callback({ success: true, result: laneAlleyList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

/**
 * 取得目標鄉鎮市區的交叉路口主要道路清單
 * @param {string} countyCode - 要取得路名清單的鄉鎮縣市代碼。
 * @param {string} townCode - 要取得路名清單的鄉鎮市區代碼。
 * @param {function} callback - 取得路名清單後的回呼。
 */
APIServiceController.prototype.getRoadMList = function (countyCode, townCode, callback) {
    let url = "https://api.nlsc.gov.tw/idc/ListRoadM/" + countyCode + "/" + townCode;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let roads = xml.getElementsByTagName("road");
            let roadList = [];
            for (var i = 0; i < roads.length; i++) {
                roadList.push(roads[i].children[0].childNodes[0].nodeValue) //路名
            }
            callback && callback({ success: true, result: roadList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

/**
 * 取得目標鄉鎮市區的交叉路口主要道路清單
 * @param {string} countyCode - 要取得路名清單的鄉鎮縣市代碼。
 * @param {string} keyword - 要取得路名清單的關鍵字。
 * @param {function} callback - 取得路名清單後的回呼。
 */
APIServiceController.prototype.getTextQueryRoadList = function (countyCode, keyword, callback) {
    let url = "https://api.nlsc.gov.tw/idc/TextQueryRoad/" + countyCode + "/" + keyword;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let roads = xml.getElementsByTagName("road");
            let roadList = [];
            for (var i = 0; i < roads.length; i++) {
                roadList.push({
                    name: roads[i].children[0].childNodes[0].nodeValue,//路名
                    townCode: roads[i].children[1].childNodes[0].nodeValue,//鄉鎮市區代碼
                    townName: roads[i].children[2].childNodes[0].nodeValue,//鄉鎮市區名稱
                }) 
            }
            callback && callback({ success: true, result: roadList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

/**
 * 取得目標道路的交叉路口清單
 * @param {string} countyCode - 要取得交叉路口清單的鄉鎮縣市代碼。
 * @param {string} townCode - 要取得交叉路口清單的鄉鎮市區代碼。
 * @param {string} roadName - 要取得交叉路口清單的路名。
 * @param {function} callback - 取得路名清單後的回呼。
 */
APIServiceController.prototype.getCrossRoadList = function (countyCode, townCode, roadName, callback) {
    let url = "https://api.nlsc.gov.tw/idc/ListRoadCross/" + countyCode + "/" + townCode + "/" + roadName;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let crossroads = xml.getElementsByTagName("crossRoad");
            let crossroadList = [];
            for (var i = 0; i < crossroads.length; i++) {
                crossroadList.push({
                    name: crossroads[i].children[0].childNodes[0].nodeValue,//路名
                    x: crossroads[i].children[1].childNodes[0].nodeValue,//x
                    y: crossroads[i].children[2].childNodes[0].nodeValue//y
                }) 
            }
            callback && callback({ success: true, result: crossroadList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

/**
 * 單點坐標取得行政區
 * @param {string} x - x坐標。
 * @param {string} y - y坐標。
 * @param {string} epsg - 坐標使用的epsg，預設4326。
 * @param {function} callback - 取得行政區資訊後的回呼。
 */
APIServiceController.prototype.getAdministrativeInformationByPoint = function (x, y, epsg, callback) {
    let url = "	https://api.nlsc.gov.tw/other/TownVillagePointQuery/" + x + "/" + y + "/" + epsg;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let item = xml.getElementsByTagName("townVillageItem");
            let information = {};
            information.cityCode = item[0].children[0].childNodes[0].nodeValue;  //getElementsByTagName("ctyCode")
            information.ctyName = item[0].children[1].childNodes[0].nodeValue;  //getElementsByTagName("ctyName")
            information.townCode = item[0].children[2].childNodes[0].nodeValue;  //getElementsByTagName("townCode")
            information.townName = item[0].children[3].childNodes[0].nodeValue;  //getElementsByTagName("townName")
            information.officeCode = item[0].children[4].childNodes[0].nodeValue;  //getElementsByTagName("officeCode")
            information.officeName = item[0].children[5].childNodes[0].nodeValue;  //getElementsByTagName("officeName")
            information.sectCode = item[0].children[6].childNodes[0].nodeValue;  //getElementsByTagName("sectCode")
            information.sectName = item[0].children[7].childNodes[0].nodeValue;  //getElementsByTagName("sectName")
            information.villageCode = item[0].children[8].childNodes[0].nodeValue;  //getElementsByTagName("villageCode")
            information.villageName = item[0].children[9].childNodes[0].nodeValue;  //getElementsByTagName("villageName")

            callback && callback({ success: true, result: information })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
/**
 * 取得圖資說明
 * @param {any} id wmts圖資的id
 * @param {any} callback 查詢結束後的回呼
 */
APIServiceController.prototype.getLayerInformationFromExternal = function (id, callback) {
    let url = "https://api.nlsc.gov.tw/other/MapLayerInfo";
    if (id)
        url += "/" + id;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let data = result.responseText;
            data = JSON.parse(data);
            callback && callback({ success: true, list: data })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
APIServiceController.prototype.getLayerInformationFromBackend = function (MapGuid) {
    if (MapGuid == null) {
        return Promise.reject(new Error("參數錯誤"));
    }

    let url = new URL(window.URL_SET.SYSTEM_MANAGER_URL + "/API/FrontMapMenu.aspx");
    let params = new URLSearchParams({
        type: "GetMapDescription",
        Language: languageSelector.getCurrentLanguage(),
        MapGuid: MapGuid
    });
    return fetch(url, {
        method: "POST",
        body: params,
    })
        .then(res => res.json())
        .then(response => {
            return { list: response, success: true };
        })
        .catch(error => console.error('Error:', error));
}
/**
 * 模糊檢索(需要權限)
 * @param {string} queryText - 要做模糊檢索的字串。
 * @param {function} callback - 取得結果後的回呼。
 * @param {number} amount - 回傳結果的數量，預設為10。
 * @param {string} auxiliaryCondition - 輔助條件(非必要)，可以為縣市代碼或參考點(WGS84)。例如："E"、"120.666843/24.163926"。
 */
APIServiceController.prototype.fuzzySearch = function (queryText, callback, amount, auxiliaryCondition) {
    let url = "https://api.nlsc.gov.tw/idc/TextQueryMap/" + queryText;
    if (amount !== undefined)
        url += "/" + amount;
    if (auxiliaryCondition !== undefined)
        url += "/" + auxiliaryCondition;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let item = xml.getElementsByTagName("ITEM");
            let itemList = [];
            for (var i = 0; i < item.length; i++) {
                if (!item[i].children[1].childNodes[0] || !item[i].children[2].childNodes[0]) 
                    continue;
                let keys = item[i].children[1].childNodes[0].nodeValue.split(",");     //第二個childeren是該筆資料的關鍵字
                let locationText = item[i].children[2].childNodes[0].nodeValue.split(",");     //第三個childeren是該筆資料的位置
                let locationNumber = [Number(locationText[0]), Number(locationText[1])];
                itemList.push({
                    content: item[i].children[0].childNodes[0].nodeValue,  //第一個children是該筆資料的文字內容
                    key: keys,
                    location: locationNumber,
                    remark: item[i].children[3].childNodes[0].nodeValue     //第四個childeren為備註
                })
            }
            callback && callback({ success: true, result: itemList });
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
/**
 * 模糊檢索門牌(需要權限)
 * @param {string} queryText - 要做模糊檢索的字串。
 * @param {function} callback - 取得結果後的回呼。
 * @param {number} amount - 回傳結果的數量，預設為10。
 * @param {string} countyCode - 縣市代碼(非必要)。
 */
APIServiceController.prototype.fuzzySearchAddress = function (queryText, callback, amount, countyCode) {
    let url = "https://api.nlsc.gov.tw/idc/TextQueryAddress/" + queryText;
    if (amount !== undefined)
        url += "/" + amount;
    if (countyCode !== undefined)
        url += "/" + countyCode;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let item = xml.getElementsByTagName("addressItem");
            let itemList = [];
            for (var i = 0; i < item.length; i++) {
                let address = item[i].getElementsByTagName("content")[0].innerHTML; /*item[i].getElementsByTagName("content").childNodes[0].nodeValue;*/     //門牌
                let locationText = item[i].getElementsByTagName("location")[0].innerHTML.split(",");/* item[i].children[2].childNodes[0].nodeValue.split(",");*/     //位置
                let locationNumber = [Number(locationText[0]), Number(locationText[1])];
                itemList.push({
                    address: address,  //門牌
                    location: locationNumber    //位置
                })
            }
            callback && callback({ success: true, result: itemList})
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

///**
// * 取得目標鄉鎮市區的地段清單
// * @param {string} countyCode - 要取得地段清單的鄉鎮縣市代碼。
// * @param {string} townCode - 要取得地段清單的鄉鎮市區代碼。
// * @param {function} callback - 取得地段清單後的回呼。
// */
APIServiceController.prototype.getLandSectionList = function (countyCode, townCode, callback) {
    let url = "https://api.nlsc.gov.tw/other/ListLandSection/" + countyCode + "/" + townCode;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let xml = result.responseXML;
            let landSections = xml.getElementsByTagName("sectItem");
            let landSectionList = [];
            for (var i = 0; i < landSections.length; i++) {
                if (!landSections[i].children[2].childNodes[0] || !landSections[i].children[3].childNodes[0])
                    continue;
                landSectionList.push({
                    landSectionCode: landSections[i].children[2].childNodes[0].nodeValue,  //第一個children是地段代碼
                    landSectionName: landSections[i].children[3].childNodes[0].nodeValue    //第二個childeren是地段名稱
                });
            }
            callback && callback({ success: true, result: landSectionList })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}

/**
 * 地號定位(需要權限)
 * @param {string} countyCode - 定位地號的縣市代碼。
 * @param {string} landSection - 定位地號的地段代碼。
 * @param {string} landNumber - 定位地號。
 * @param {function} callback - 取得地段清單後的回呼。。
 */
APIServiceController.prototype.getLandNumberPosition = function (countyCode, landSection, landNumber, callback) {
    let url = "https://landmaps.nlsc.gov.tw/S_Maps_WebService/qryLand?xml=<SQUIDReq><ServiceReq><Body><QueryRequest><QueryType>GetLandPositionLongitudeLatitude</QueryType><City>" +
        countyCode + "</City><Sec>" + landSection + "</Sec><No>" + landNumber + "</No></QueryRequest></Body></ServiceReq></SQUIDReq>";

    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let parser = new DOMParser();
            let xml = parser.parseFromString(result.responseText.toLowerCase(), "text/xml");
            let item = xml.getElementsByTagName("response");
            let longitude = item[0].getElementsByTagName("longitude")[0];
            let latitude = item[0].getElementsByTagName("latitude")[0];
            let location = [];
            if (longitude && latitude) {
                location = [Number(longitude.innerHTML), Number(latitude.innerHTML)];
            }

            callback && callback({ success: true, result: location })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
/**
 * 查詢文教設施
 * @param {Number} longitude 查詢中心點經度
 * @param {Number} latitude 查詢中心點緯度
 * @param {Number} radius 查詢半徑(公尺)
 * @param {Function} callback 查詢後的回呼
 */
APIServiceController.prototype.searchEducationFacilities = function (longitude, latitude, radius, callback) {
    let url = "https://api.nlsc.gov.tw/other/MarkBufferAnlys/edu/" + longitude + "/" + latitude + "/" + radius;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let data = result.responseText;
            data = JSON.parse(data);            
            callback && callback({ success: true, result: data })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
/**
 * 查詢醫療設施
 * @param {Number} longitude 查詢中心點經度
 * @param {Number} latitude 查詢中心點緯度
 * @param {Number} radius 查詢半徑(公尺)
 * @param {Function} callback 查詢後的回呼
 */
APIServiceController.prototype.searchMedicalFacilities = function (longitude, latitude, radius, callback) {
    let url = "https://api.nlsc.gov.tw/other/MarkBufferAnlys/med/" + longitude + "/" + latitude + "/" + radius;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let data = result.responseText;
            data = JSON.parse(data);
            callback && callback({ success: true, result: data })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
/**
 * 查詢工商設施
 * @param {Number} longitude 查詢中心點經度
 * @param {Number} latitude 查詢中心點緯度
 * @param {Number} radius 查詢半徑(公尺)
 * @param {Function} callback 查詢後的回呼
 */
APIServiceController.prototype.searchBusinessFacilities = function (longitude, latitude, radius, callback) {
    let url = "https://api.nlsc.gov.tw/other/MarkBufferAnlys/bus/" + longitude + "/" + latitude + "/" + radius;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let data = result.responseText;
            data = JSON.parse(data);
            callback && callback({ success: true, result: data })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
/**
 * 查詢鄰避設施
 * @param {Number} longitude 查詢中心點經度
 * @param {Number} latitude 查詢中心點緯度
 * @param {Number} radius 查詢半徑(公尺)
 * @param {Function} callback 查詢後的回呼
 */
APIServiceController.prototype.searchDisgustFacilities = function (longitude, latitude, radius, callback) {
    let url = "https://api.nlsc.gov.tw/other/MarkBufferAnlys/dis/" + longitude + "/" + latitude + "/" + radius;
    HttpRequest.sendRequest({
        url: url,
        success: function (result) {
            let data = result.responseText;
            data = JSON.parse(data);
            callback && callback({ success: true, result: data })
        },
        error: function (code) {
            console.warn("請求失敗(" + url + ") code：" + code);
            callback && callback({ success: false, code: code })
        }
    });
}
/**
 * 取得內政部DTM加值應用服務介接清單
 */
APIServiceController.prototype.getDTMServiceList = function () {
    /*todo包含主要項目 次要項目 提供輸入種類*/
}

/**
 * 
 */
APIServiceController.prototype.getDTMServiceInformation = function (analysisName, functionName) {
    let analysis = DTM_API_SERVICE_LIST.find(function (value) { return value.name === analysisName; });
    let functionInformation = analysis.functions.find(function (value) { return value.name === functionName });

    return functionInformation;
}
/**
 * 取得地政司數值地形模型加值應用服務分析結果
 * @param {Object} setting 服務相關分析參數
 * @param {String} setting.apiName 分析服務的種類名稱。
 * @param {String} setting.functionName 分析服務的方法名稱。
 * @param {any} setting.geometry 指定分析範圍的Geometry。
 * @param {String} setting.demName 指定分析的dem名稱。
 * @param {Object} setting.parameter 指定分析服務相關參數。
 * @param {String} setting.apiKey 若選擇5米DTM則需要apiKey。
 * @param {Function} callback 分析完成後的回呼。
 */
APIServiceController.prototype.getDTMAnalysisResult = function (setting,callback) {
    if (!setting.apiKey)
        setting.apiKey = "";
    if (!setting.apiName || !setting.functionName || !setting.geometry) {
        console.error("缺少必要參數");
        return;
    }

    let url = "";
    if (setting.apiNew) {
        url = `Proxy/Oview??https://dtm-openapi.colife.org.tw/api/${setting.apiName}/${setting.functionName}`;
        url += "/" + this.makeGeometryWKT_(setting.geometry);
        url += "/" + setting.demName;
        url += "/" + setting.apiKey;
    } else {
        url = "Proxy/Oview?http://dtm.moi.gov.tw/services/" + setting.apiName + "/" + setting.apiName + ".asmx/" + setting.functionName + "?apikey=" + setting.apiKey;
        url += "&wkt=" + this.makeGeometryWKT_(setting.geometry);

        if(setting.demName){
            url += "&data=" + setting.demName;
        }

        if (setting.parameter) {
            let keys = Object.keys(setting.parameter);
            for (let i = 0; i < keys.length; i++) {
                url += "&" + keys[i] + "=" + setting.parameter[keys[i]];
            }
        }
    }
    fetch(url)
        .then(res=>res.json())
        .then((result) => {
            callback && callback({ success: true, result})
        })
        .catch(e => {
            console.warn("請求失敗(" + url + ") code：" + e);
            callback && callback({ success: false, code: e })
        });
}
/**
 * 將Geometry轉為WKT(Well-Known Text)
 * @param {any} geometry
 */
APIServiceController.prototype.makeGeometryWKT_ = function (geometry) {
    let wkt = "";
    if (geometry instanceof GeoPoint || geometry instanceof Geo3DPoint) {
        wkt = "POINT(" + geometry.x + " " + geometry.y + ")";
    }
    /*多點再說吧*/
    else if (geometry instanceof GeoPolyline) {
        wkt = "LINESTRING(" + geometry.Buffer[0].x + " " + geometry.Buffer[0].y;
        for (var i = 1; i < geometry.Buffer.length; i++) {
            wkt += "," + geometry.Buffer[i].x + " " + geometry.Buffer[i].y;
        }
        wkt += ")";
    }
    else if (geometry instanceof CRect) {
        wkt = "POLYGON((";
        wkt += geometry.left + " " + geometry.top + ",";
        wkt += geometry.right + " " + geometry.top + ",";
        wkt += geometry.right + " " + geometry.bottom + ",";
        wkt += geometry.left + " " + geometry.bottom + ",";
        wkt += geometry.left + " " + geometry.top;
        wkt += "))";
    }
    else if (geometry instanceof GeoPolygonSet) {
        geometry = geometry.Bounds[0];
        wkt = "POLYGON((";
        for (var i = 0; i < geometry.Buffer.length; i++) {
            wkt += geometry.Buffer[i].x + " " + geometry.Buffer[i].y + ",";
        }
        wkt += geometry.Buffer[0].x + " " + geometry.Buffer[0].y;
        wkt += "))";
    }
    else if (geometry instanceof GeoPolygon) {
        wkt = "POLYGON((";
        for (var i = 0; i < geometry.Buffer.length; i++) {
            wkt += geometry.Buffer[i].x + " " + geometry.Buffer[i].y + ",";
        }
        wkt += geometry.Buffer[0].x + " " + geometry.Buffer[0].y;
        wkt += "))";
    }
    return wkt;
}

const DTM_API_SERVICE_LIST = [
    {
        title: "坡度分析",
        name: "slope",
        functions: [
            {
                title: "取得坡度分級影像地圖(6級)",
                name: "getSlopeImageFileLV6",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: []
            },
            {
                title: "取得坡度分級影像地圖(7級)",
                name: "getSlopeImageFileLV7",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: []
            },
            {
                title: "災害潛勢坡度分級",
                name: "getImageDPLV6",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: []
            },
            {
                title: "坡度大於30%分級影像地圖",
                name: "getSlopeImageFile30Percent",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: []
            },
        ]
    },
    {
        title: "坡向分析",
        name: "aspect",
        functions: [
            {
                title: "取得坡向分級影像",
                name: "getAspectImageFile",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: []
            }
        ]
    },
    {
        title: "高程陰影圖",
        name: "hillshade",
        functions: [
            {
                title: "取得高程陰影圖影像",
                name: "getImageFile",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: []
            }
        ]
    },
    {
        title: "八方位陰影圖",
        name: "hillshadeAz",
        functions: [
            {
                title: "取得八方位陰影圖影像",
                name: "getImageFile",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: [
                    {
                        title: "方位角",
                        name: "angle",
                        tag: "input",
                        type: "number",
                        min: 0,
                        max: 315,
                        step: 45,
                        value: 0,
                    }
                ]
            }
        ]
    },
    {
        title: "開闊度分析",
        name: "openness",
        functions: [
            {
                title: "取得開闊度分析影圖影像",
                name: "getImageFile",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: [
                    {
                        title: "開闊度半徑(公尺)",
                        name: "radius",
                        tag: "select",
                        options: [
                            {
                                text: "正開闊50m",
                                value: 50
                            },
                            {
                                text: "正開闊100m",
                                value: 100
                            },
                            {
                                text: "正開闊250m",
                                value: 250
                            },
                            {
                                text: "正開闊500m",
                                value: 500
                            },
                            {
                                text: "正開闊1000m",
                                value: 1000
                            },
                            {
                                text: "負開闊50m",
                                value: -50
                            },
                            {
                                text: "負開闊100m",
                                value: -100
                            },
                            {
                                text: "負開闊250m",
                                value: -250
                            },
                            {
                                text: "負開闊500m",
                                value: -500
                            },
                            {
                                text: "負開闊1000m",
                                value: -1000
                            }
                        ]
                    }
                ]
            }
        ]
    },
    {
        title: "透空度分析",
        name: "getsvf",
        functions: [
            {
                title: "取得透空度分析影像",
                name: "getImageFile",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: [
                    {
                        title: "半徑(公尺)",
                        name: "radius",
                        tag: "select",
                        options: [
                            {
                                text: "50m",
                                value: 50
                            },
                            {
                                text: "100m",
                                value: 100
                            },
                            {
                                text: "250m",
                                value: 250
                            },
                            {
                                text: "500m",
                                value: 500
                            },
                            {
                                text: "1000m",
                                value: 1000
                            }
                        ]
                    }
                ]
            }
        ]
    },
    {
        title: "路線剖面分析",
        name: "pathprofile",
        functions: [
            {
                title: "取得路線剖面坐標資訊",
                name: "getPathProfile",
                inputType: [InputType.SURFACE_POLYLINE],
                parameter: [
                    {
                        title: "推估間隔",
                        name: "stepSizeValue",
                        tag: "input",
                        type: "number",
                        value: 100
                    }
                ]
            }
        ]
    },
    {
        title: "縱橫斷面分析",
        name: "lineprofile",
        functions: [
            {
                title: "取得縱橫斷面座標資訊",
                name: "getLineProfile",
                inputType: [InputType.SURFACE_POLYLINE],
                maxStep: 2,
                parameter: [
                    {
                        title: "推估間隔",
                        name: "stepSizeValue",
                        tag: "input",
                        type: "number",
                        value: 100
                    },
                    {
                        title: "橫斷面長度",
                        name: "LineLength",
                        tag: "input",
                        type: "number",
                        value: 100
                    },
                    {
                        title: "橫斷面推估間隔",
                        name: "LineStepSize",
                        tag: "input",
                        type: "number",
                        value: 10                        
                    }
                ]
            },
            {
                title: "取得縱橫斷面示意圖",
                name: "getGraph",
                inputType: [InputType.SURFACE_POLYLINE],
                parameter: [
                    {
                        title: "推估間隔",
                        name: "stepSizeValue",
                        tag: "input",
                        type: "number",
                        value: 100
                    }
                ]
            }
        ]
    },
    {
        title: "多色地圖",
        name: "mcrif",
        functions: [
            {
                title: "",
                name: "",
                inputType: [],
                parameter: [
                    {
                        title: "",
                        name: "",
                        tag: "",
                        type: "",
                        min: 0,
                        max: 0,
                        step: 0,
                        value: 0
                    }
                ]
            }
        ]
    },
    {
        title: "不同時期數值地形模型差異分析",
        name: "dtmdiff",
        functions: [
            {
                title: "取得不同時期差異數值",
                name: "getDiffData",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: [
                    {
                        title: "比較資料",
                        name: "dataB",
                        tag: "MutuallyExclusiveOptions",
                        options: [
                            {
                                text: "20M TW DEM (99-104)",
                                value: "TW_DLA_20110101_20161101_20M_3826_DEM"
                            },
                            {
                                text: "20M TW DEM (92-94)",
                                value: "TW_DLA_20010814_20061226_20M_3826_DEM"
                            }
                        ]
                    },
                    // {
                    //     title: "比較數值資料B",
                    //     name: "dataB",
                    //     tag: "MutuallyExclusiveOptions",
                    //     options: [
                    //         {
                    //             text: "20M TW DEM (99-104)",
                    //             value: "TW_DLA_20110101_20161101_20M_3826_DEM"
                    //         },
                    //         {
                    //             text: "20M TW DEM (92-94)",
                    //             value: "TW_DLA_20010814_20061226_20M_3826_DEM"
                    //         }
                    //     ]
                    // }
                    // {
                    //     title: "",
                    //     name: "",
                    //     tag: "",
                    //     type: ""
                    // }
                ]
            }
        ]
    },
    {
        title: "挖填方分析",
        name: "cutfill",
        functions: [
            {
                title: "取得視域範圍分析",
                name: "getImage",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: [
                    {
                        title: "挖填方高程值(公尺)",
                        name: "height",
                        tag: "input",
                        type: "number",
                        min: 0,
                        max: 100,
                        step: 1,
                        value: 20
                    }
                ]
            }
        ]
    },
    {
        title: "近似高程分析",
        name: "polate",
        functions: [
            {
                title: "",
                name: "",
                inputType: [],
                parameter: [
                    {
                        title: "",
                        name: "",
                        tag: "",
                        type: ""
                    }
                ]
            }
        ]
    },
    {
        title: "視域範圍分析",
        name: "viewshed",
        functions: [
            {
                title: "取得視域範圍分析",
                name: "getImageFile",
                inputType: [InputType.SURFACE_POINT],
                parameter: [
                    {
                        title: "可視半徑(公尺)",
                        name: "distance_range",
                        tag: "input",
                        type: "number",
                        min: 0,
                        max: 5000,
                        value: 100
                    },
                    {
                        title: "眼睛高度(公尺)",
                        name: "H",
                        tag: "input",
                        type: "number",
                        value: 1
                    },
                    {
                        title: "地球曲率",
                        name: "EarthCurve",
                        tag: "input",
                        type: "radio",
                        labels: [
                            {
                                text: "是",
                                value: 1
                            },
                            {
                                text: "否",
                                value: 0
                            }
                        ]
                    }
                ]
            }
        ]
    },
    {
        title: "等高線計算",
        name: "contour",
        functions: [
            {
                title: "等高線計算",
                name: "getImage",
                inputType: [InputType.SURFACE_RECTANGLE],
                parameter: [
                    // {
                    //     title: "",
                    //     name: "",
                    //     tag: "",
                    //     type: "",
                    // }
                ]
            }
        ]
    },
    {
        title: "高程立體透視圖",
        name: "getstl",
        functions: [
            {
                title: "",
                name: "",
                inputType: [],
                parameter: [
                    {
                        title: "",
                        name: "",
                        tag: "",
                        type: ""
                    }
                ]
            }
        ]
    }
]

export {APIServiceController}