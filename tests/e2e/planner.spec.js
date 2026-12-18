import { test, expect } from "@playwright/test";
const places = {
  Rome: {name:"Rome",latitude:41.9,longitude:12.5,timezone:"Europe/Rome"},
  Munich: {name:"Munich",latitude:48.14,longitude:11.58,timezone:"Europe/Berlin"},
  Sofia: {name:"Sofia",latitude:42.7,longitude:23.3,timezone:"Europe/Sofia"},
  Burgas: {name:"Burgas",latitude:42.5,longitude:27.5,timezone:"Europe/Sofia"},
  Plovdiv: {name:"Plovdiv",latitude:42.1,longitude:24.7,timezone:"Europe/Sofia"}
};
let state;
test.beforeEach(async({page})=>{
  state={rate:false,empty:false,noRoute:false,requests:0,temp:10,feels:8};
  await page.route("https://geocoding-api.open-meteo.com/**",async r=>{
    const name=new URL(r.request().url()).searchParams.get("name");
    const burgas={...places.Burgas,name:"Бургас",admin1:"Бургас",country:"България"};
    const p=places[name] || (name==="Бургас"?burgas:name==="София"?{...places.Sofia,name:"София"}:null);
    await r.fulfill({json:{results:name==="Бур"?[burgas,{name:"Буря",admin1:"Габрово",country:"България",latitude:43,longitude:25,timezone:"Europe/Sofia"}]:p?[p]:[]}});
  });
  await page.route("https://router.project-osrm.org/**",async r=>{
    const coords=new URL(r.request().url()).pathname.split("/").at(-1).split(";").map(x=>x.split(",").map(Number));
    const make=duration=>({distance:100000*(coords.length-1),duration:duration*(coords.length-1),geometry:{coordinates:coords},legs:coords.slice(1).map(()=>({duration,distance:100000,annotation:{duration:[duration],distance:[100000]}}))});
    await r.fulfill({json:{routes:state.noRoute?[]:[make(3600),make(5400)]}});
  });
  await page.route("https://api.open-meteo.com/**",async r=>{
    state.requests++;
    if(state.rate){await r.fulfill({status:429,json:{error:true}});return;}
    const n=new URL(r.request().url()).searchParams.get("latitude").split(",").length;
    const start=Math.floor(Date.now()/3600000)*3600-3600;
    const time=Array.from({length:168},(_,i)=>start+i*3600);
    const hourly={time};
    for(const [k,v] of Object.entries({temperature_2m:state.temp,apparent_temperature:state.feels,relative_humidity_2m:70,precipitation_probability:40,wind_speed_10m:12,weather_code:state.code ?? 61,precipitation:0.5,wind_gusts_10m:20,visibility:10000,snowfall:0})) hourly[k]=time.map(()=>v);
    if(state.empty) hourly.time=[];
    const report={timezone:"Europe/Sofia",hourly};
    await r.fulfill({json:n===1?report:Array.from({length:n},()=>report)});
  });
  await page.route("https://tiles.openfreemap.org/**",r=>r.fulfill({json:{version:8,sources:{},layers:[{id:"background",type:"background",paint:{"background-color":"#24344a"}}]}}));
});
const open = page=>page.goto("/?lang=en&origin=Sofia&destination=Burgas");
test("default route is Rome to Munich if location is denied",async({page})=>{
  await page.addInitScript(()=>Object.defineProperty(navigator,"geolocation",{value:{getCurrentPosition:(_,reject)=>reject({code:1})},configurable:true}));
  await page.goto("/");
  await expect(page.locator("h1")).toHaveText("RomeMunich");
  await expect(page.locator('input[name="origin"]')).toHaveValue("Rome");
  await expect(page.locator('input[name="destination"]')).toHaveValue("Munich");
});
test("startup location waits for opt-in and clears demo destination",async({page,context})=>{
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({latitude:42.1,longitude:24.7});
  let reverseCalls=0;
  await page.route("https://api.bigdatacloud.net/**",async route=>{
    reverseCalls++;
    await route.fulfill({json:{city:"Plovdiv",countryCode:"BG"}});
  });
  await page.goto("/");
  await expect(page.locator("h1")).toHaveText("RomeMunich");
  const invite = page.getByText("Personalize WeatherRoute with your current location.");
  await expect(invite).toBeHidden();
  expect(reverseCalls).toBe(0);
  await expect(invite).toBeVisible({timeout:15000});
  await expect(page.getByRole("dialog",{name:"Personalize WeatherRoute"})).toBeVisible();
  expect(reverseCalls).toBe(0);
  await page.getByRole("button",{name:"Use my location",exact:true}).click();
  await expect(page.locator('input[name="destination"]')).toHaveValue("");
  await expect(page.locator("#options")).toContainText("Example route");
  await expect(page.locator("h1")).toHaveText("RomeMunich");
  await expect(page.locator('input[name="destination"]')).toBeFocused();
  await expect(page.locator('input[name="origin"]')).toHaveValue("Plovdiv");
  expect(reverseCalls).toBe(1);
  const zone=await page.evaluate(()=>Intl.DateTimeFormat().resolvedOptions().timeZone);
  await expect(page.locator(".user-timezone")).toContainText(zone);
  await page.reload();
  await expect(page.locator('input[name="origin"]')).toHaveValue("Plovdiv");
  await expect(page.locator('input[name="destination"]')).toHaveValue("");
  await page.locator('input[name="destination"]').fill("Munich");
  await page.getByRole("button",{name:"Show route"}).click();
  await expect(page.locator("h1")).toHaveText("PlovdivMunich");
  const first=page.locator('select[name="depart"] option').nth(1);
  const value=Number(await first.getAttribute("value"));
  const expected=await page.evaluate(stamp=>new Intl.DateTimeFormat("en-GB",{hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).format(new Date(stamp*1000)),value);
  await expect(first).toContainText(expected);
});
test("route, map, forecast selection, alternatives and departure comparison",async({page})=>{
  await open(page);
  await expect(page.locator("h1")).toHaveText("SofiaBurgas");
  await expect(page.locator("#options button")).toHaveCount(2);
  await expect(page.locator(".later")).toContainText("40%");
  await expect(page.locator(".later")).toContainText("Highest chance of rain/snow along route");
  await page.locator("#options button").nth(1).click();
  await expect(page.locator("#options button").nth(1)).toHaveAttribute("aria-pressed","true");
  await page.locator("#track .stop").last().click();
  await expect(page.locator("#details .top b")).toHaveText("Burgas");
  await expect(page.locator("#scene .pin").last()).toHaveAttribute("aria-pressed","true");
});
test("high-risk pins remain colored and labels do not cover markers",async({page})=>{
  state.code=65;
  await open(page);
  const pins=page.locator("#scene .pin");
  await expect(pins.last()).toHaveAttribute("data-risk-level","2");
  await expect(pins.last()).toHaveCSS("background-color","rgb(255, 135, 111)");
  await expect(pins.last()).toHaveAttribute("aria-pressed","false");
  await expect(page.locator("#track .stop").last()).toContainText("High risk");
  const checkLabels=()=>page.evaluate(()=>{
    const markers=[...document.querySelectorAll("#scene .pin")].map(p=>p.getBoundingClientRect());
    return [...document.querySelectorAll("#scene .pin span[data-placement]")].every(l=>{
      const a=l.getBoundingClientRect();
      return markers.every(b=>a.right<=b.left || a.left>=b.right || a.bottom<=b.top || a.top>=b.bottom);
    });
  });
  expect(await checkLabels()).toBe(true);
  await page.locator("#track .stop").last().click();
  expect(await checkLabels()).toBe(true);
  await expect(pins.first()).toHaveCSS("background-color","rgb(255, 135, 111)");
});
test("waypoint, reverse trip, expired departure",async({page})=>{
  await page.goto("/?lang=en&origin=Sofia&destination=Burgas&via1=Plovdiv&depart=1");
  await expect(page.locator("#options")).toContainText("Showing departure now");
  await expect(page.locator("#track")).toContainText("Plovdiv");
  await page.getByRole("button",{name:"Swap cities"}).click();
  await expect(page.locator("h1")).toHaveText("BurgasSofia");
  await expect(page.locator("#track")).toContainText("Plovdiv");
});
test("desktop city weather card is compact beside hourly forecast",async({page})=>{
  await page.setViewportSize({width:1280,height:900});
  await page.goto("/?city=true&origin=Rome");
  const card=page.locator("#details"), hours=page.locator(".city-hours"), track=page.locator("#track");
  await expect(card).toBeVisible();
  await expect(track).toHaveCSS("display","grid");
  await expect(track.locator(".forecast-day")).toHaveCount(2);
  await expect(track.locator(".forecast-day-title").first()).toBeVisible();
  await expect(hours).toHaveCSS("background-color","rgb(16, 26, 41)");
  await expect(hours).toHaveCSS("border-top-width","1px");
  const a=await card.boundingBox(), b=await hours.boundingBox();
  expect(a.width).toBeLessThanOrEqual(440);
  expect(b.x).toBeGreaterThan(a.x+a.width);
  await page.locator("#track .stop").last().click();
  await expect(page.getByRole("button",{name:"Next point"})).toBeDisabled();
  await page.setViewportSize({width:360,height:800});
  await expect(track).toHaveCSS("display","grid");
  await expect(track.locator(".forecast-day")).toHaveCount(2);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();
});
test("route is active by default and both navigation tabs remain visible",async({page})=>{
  await page.goto("/");
  const route=page.getByRole("button",{name:"Route",exact:true});
  const city=page.getByRole("button",{name:"City",exact:true});
  await expect(route).toHaveAttribute("aria-pressed","true");
  await expect(city).toHaveAttribute("aria-pressed","false");
  await expect(page.locator("h1")).toHaveText("RomeMunich");
  await city.click();
  await expect(city).toHaveAttribute("aria-pressed","true");
  await expect(page.locator("#map")).toHaveCount(0);
  await expect(page.locator(".city-hours")).toBeVisible();
  await route.click();
  await expect(route).toHaveAttribute("aria-pressed","true");
  await expect(page.locator("h1")).toHaveText("RomeMunich");
  await expect(page.locator("#map")).toBeVisible();
});
test("city mode, no chart and bounded hourly selection",async({page})=>{
  await open(page);
  await page.getByRole("button",{name:"City",exact:true}).click();
  await expect(page.locator("h1")).toHaveText("Sofia");
  await page.locator("#days").selectOption("1");
  await expect(page.locator("#track .forecast-day")).toHaveCount(1);
  const count=await page.locator("#track .stop").count();
  expect(count).toBeGreaterThan(0);
  expect(count).toBeLessThanOrEqual(25);
  await expect(page.locator("#map")).toHaveCount(0);
  await page.locator("#track .stop").last().click();
  await expect(page.getByRole("button",{name:"Next point"})).toBeDisabled();
  await expect(page.locator("#lang")).toHaveCount(0);
  await expect(page.locator("html")).toHaveAttribute("lang","en");
});
test("rate limit and explicit recovery",async({page})=>{
  state.rate=true; await open(page);
  await expect(page.locator("#result")).toContainText("Rate limit reached");
  expect(state.requests).toBe(1);
  state.rate=false;
  await page.getByRole("button",{name:"Retry",exact:true}).click();
  await expect(page.locator("h1")).toHaveText("SofiaBurgas");
});
test("unknown city, identical cities and no route",async({page})=>{
  await page.goto("/?lang=en&origin=Unknown&destination=Burgas");
  await expect(page.locator("#result")).toContainText("Check the city names");
  await page.goto("/?lang=en&origin=Sofia&destination=Sofia");
  await expect(page.locator("#result")).toContainText("Choose different locations");
  state.noRoute=true; await open(page);
  await expect(page.locator("#result")).toContainText("No route available");
});
test("malformed weather and mobile layout",async({page})=>{
  state.empty=true; await open(page);
  await expect(page.locator("#result")).toContainText("Incomplete weather data");
  state.empty=false;
  await page.getByRole("button",{name:"Retry",exact:true}).click();
  await expect(page.locator("h1")).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1)).toBeTruthy();
});

test("Cyrillic autocomplete at three characters and keyboard selection",async({page})=>{
  await open(page);
  await expect(page.locator("h1")).toHaveText("SofiaBurgas");
  const input=page.locator('input[name="destination"]');
  await input.fill("Бу");
  await expect(input).toHaveAttribute("aria-expanded","false");
  await input.fill("Бур");
  await expect(page.locator("#suggest-destination [role=option]")).toHaveCount(2);
  await expect(page.locator("#suggest-destination")).toContainText("Бургас");
  await input.press("ArrowDown");
  await input.press("Enter");
  await expect(input).toHaveValue("Бургас");
  await expect(input).toHaveAttribute("aria-expanded","false");
  await page.getByRole("button",{name:"Show route"}).click();
  await expect(page.locator("h1")).toHaveText("SofiaБургас");
});
test("autocomplete mouse or touch selection, escape and manual entry",async({page})=>{
  await open(page);
  await expect(page.locator("h1")).toBeVisible();
  const input=page.locator('input[name="destination"]');
  await input.fill("Бур");
  await expect(page.locator("#suggest-destination [role=option]")).toHaveCount(2);
  await input.press("Escape");
  await expect(input).toHaveAttribute("aria-expanded","false");
  await input.fill("Бур");
  // Filling the same value may not dispatch an input event; vary it explicitly.
  await input.fill("Бу");
  await input.fill("Бур");
  await page.locator("#suggest-destination [role=option]").first().click();
  await expect(input).toHaveValue("Бургас");
});

test("English only, including legacy Bulgarian links",async({page})=>{
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang","en");
  await expect(page.getByRole("button",{name:"Show route"})).toBeVisible();
  await expect(page.locator('input[name="destination"]')).toHaveValue("Munich");
  await page.goto("/?lang=bg");
  await expect(page.locator("html")).toHaveAttribute("lang","en");
  await expect(page.getByRole("button",{name:"Show route"})).toBeVisible();
  await expect(page.locator('input[name="destination"]')).toHaveValue("Munich");
  await expect(page.locator("#lang")).toHaveCount(0);
});

test("route and city temperature displays use whole degrees, including negatives",async({page})=>{
  state.temp=-2.5;state.feels=0.4;
  await open(page);
  await expect(page.locator("#details .sky strong")).toHaveText("-3°");
  await expect(page.locator("#details")).toContainText("Feels like 0°C");
  await expect(page.locator("#track")).toContainText("-3°");
  await expect(page.locator("#scene .pin").first()).toContainText("-3°");
  await page.getByRole("button",{name:"City",exact:true}).click();
  await expect(page.locator("#details .sky strong")).toHaveText("-3°");
  await expect(page.locator("#map")).toHaveCount(0);
  await expect(page.locator("#track .stop").first()).toContainText("-3°");
  await expect(page.locator("#track")).not.toContainText("-2.5°");
});


// Exercise the real Android-only controls in Chromium, using the same web assets
// the native WebView packages. This is not a native Android instrumentation test.
// Serve the packaged WebView assets at their actual Android origin.
const androidOrigin="https://appassets.androidplatform.net";
async function enableAndroidControls(page, gateway = false) {
  await page.route(androidOrigin+"/**",async route=>{
    const url=new URL(route.request().url());
    const path=url.pathname==="/"||url.pathname==="/index.html"?"/index.html":
      url.pathname==="/mobile.js"?"/android/app/src/main/assets/mobile.js":url.pathname;
    const response=await route.fetch({url:"http://127.0.0.1:8765"+path});
    if(path==="/index.html"){
      const html=(await response.text()).replace(
        '<script type="module" src="./demo.js">',
        '<script type="module" src="./mobile.js"></script><script type="module" src="./demo.js">'
      );
      await route.fulfill({response,body:html});
    }else if(gateway && path==="/providers.js"){
      const body=(await response.text()).replace("geocoding: false,","geocoding: true,").replace("routing: false,","routing: true,");
      await route.fulfill({response,body});
    }else await route.fulfill({response});
  });
}

test("staged gateway via Android origin with no embedded credentials",async({page})=>{
  await enableAndroidControls(page,true);
  const headers={"access-control-allow-origin":androidOrigin,"access-control-allow-methods":"GET, POST, OPTIONS","access-control-allow-headers":"content-type"};
  let routeCalls=0;
  await page.route("https://api.weatherroute.kalin-petrov.com/**",async r=>{
    if(r.request().method()==="OPTIONS"){await r.fulfill({status:204,headers});return;}
    expect(r.request().headers().authorization).toBeUndefined();
    const path=new URL(r.request().url()).pathname;
    if(path==="/v1/capabilities"){
      await r.fulfill({headers,json:{apiVersion:"1",geocoding:"geonames",routing:"tomtom-orbis",weather:"disabled",maxForecastDays:0}});return;
    }
    const body=r.request().postDataJSON();
    if(path==="/v1/geocode"){await r.fulfill({headers,json:{provider:"geonames",results:[places[body.name]]}});return;}
    expect(path).toBe("/v1/routes");
    routeCalls++;
    const pathPoints=body.places.map(p=>p.pos);
    const route={provider:"tomtom-orbis",distance:500000,duration:10800,path:pathPoints,points:body.places.map((p,i)=>({...p,pathIndex:i,elapsed:10800*i,etaInterpolated:false})),etaMethod:"provider-progress-with-geometry-interpolation",maxProgressGapSeconds:10800};
    await r.fulfill({headers,json:{provider:"tomtom-orbis",routes:[route]}});
  });
  await page.setViewportSize({width:360,height:800});
  await page.goto(androidOrigin+"/index.html?origin=Sofia&destination=Burgas");
  await expect(page.locator("h1")).toHaveText("SofiaBurgas");
  await expect(page.locator(".later")).toContainText("Highest chance of rain/snow along route");
  await expect(page.locator("footer")).toContainText("TomTom");
  expect(routeCalls).toBe(1);
});

test("Android settings and adjacent save: persistent saved state, reopen and remove",async({page})=>{
  await enableAndroidControls(page);
  await page.goto(androidOrigin+"/index.html?lang=en&origin=Sofia&destination=Burgas");
  const save=page.locator("#save-trip"), settings=page.getByRole("button",{name:"Settings",exact:true});
  const panel=page.locator("#settings-panel");
  await expect(save).toHaveAttribute("aria-pressed","false");
  await expect(panel).toBeHidden();
  const before=await save.boundingBox();
  await save.click();
  await expect(save).toHaveAttribute("aria-label","Saved");
  await expect(save).toHaveAttribute("aria-pressed","true");
  expect(await save.boundingBox()).toEqual(before);
  await save.click();
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem("weather-route.trips.v1")).length)).toBe(1);
  await page.reload();
  await expect(save).toHaveAttribute("aria-pressed","true");
  await settings.click();
  await expect(panel.getByRole("button",{name:"Check for updates"})).toBeVisible();
  await expect(panel.getByRole("button",{name:"Refresh"})).toBeVisible();
  await expect(panel.getByRole("button",{name:"Use my location"})).toBeVisible();
  await panel.getByRole("button",{name:"Favorites"}).click();
  await expect(page.locator("#saved")).toBeVisible();
  await page.locator("#saved").getByRole("button",{name:"Sofia → Burgas"}).click();
  await expect(save).toHaveAttribute("aria-pressed","true");
  await settings.click();
  await panel.getByRole("button",{name:"Favorites"}).click();
  await page.locator("#saved").getByRole("button",{name:"Remove"}).click();
  await expect(save).toHaveAttribute("aria-pressed","false");
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem("weather-route.trips.v1")).length)).toBe(0);
});
test("Android settings and save stay stable on narrow screens",async({page})=>{
  await page.setViewportSize({width:320,height:800});
  await enableAndroidControls(page);
  await page.goto(androidOrigin+"/index.html?lang=bg&origin=София&destination=Бургас");
  const save=page.locator("#save-trip");
  const primary=page.getByRole("button",{name:"Show route",exact:true});
  await expect(save).toBeVisible();
  const before=await save.boundingBox(), show=await primary.boundingBox();
  expect(Math.abs(before.y+before.height/2-show.y-show.height/2)).toBeLessThan(2);
  expect(before.x).toBeGreaterThanOrEqual(show.x+show.width);
  await save.click();
  await expect(save).toHaveAttribute("aria-pressed","true");
  expect(await save.boundingBox()).toEqual(before);
  await page.getByRole("button",{name:"Settings",exact:true}).click();
  await expect(page.getByRole("button",{name:"Check for updates"})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1)).toBeTruthy();
});


test("capture current README screenshots",async({page},testInfo)=>{
  test.skip(process.env.WR_SCREENSHOTS!=="1" || testInfo.project.name!=="chromium","Documentation captures only");
  await page.setViewportSize({width:1280,height:1000});
  await open(page);
  await expect(page.locator("#details .sky strong")).toBeVisible();
  await expect(page.locator("#scene .pin").first()).toBeVisible();
  await page.screenshot({path:"docs/dashboard.png",fullPage:true,animations:"disabled"});
  await page.getByRole("button",{name:"City",exact:true}).click();
  await expect(page.locator("#map")).toHaveCount(0);
  await expect(page.locator("#track .stop").first()).toBeVisible();
  await page.screenshot({path:"docs/city.png",fullPage:true,animations:"disabled"});
  await page.setViewportSize({width:390,height:844});
  await enableAndroidControls(page);
  await page.goto(androidOrigin+"/index.html?lang=en&origin=Sofia&destination=Burgas");
  await expect(page.locator("#save-trip")).toBeVisible();
  await expect(page.locator("#scene .pin").first()).toBeVisible();
  await page.screenshot({path:"docs/mobile.png",fullPage:true,animations:"disabled"});
});


test("Use my location selects the correct city only after user action",async({page,context})=>{
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({latitude:42.1,longitude:24.7});
  let reverseCalls=0;
  await page.route("https://api.bigdatacloud.net/**",async route=>{
    reverseCalls++;
    const url=new URL(route.request().url());
    expect(Number(url.searchParams.get("latitude"))).toBe(42.1);
    expect(Number(url.searchParams.get("longitude"))).toBe(24.7);
    await route.fulfill({json:{city:"Plovdiv",countryCode:"BG"}});
  });
  await open(page);
  await expect(page.locator("h1")).toHaveText("SofiaBurgas");
  expect(reverseCalls).toBe(0);
  await page.getByRole("button",{name:"Settings",exact:true}).click();
  await page.getByRole("button",{name:"Use my location"}).click();
  await expect(page.locator('input[name="origin"]')).toHaveValue("Plovdiv");
  await expect(page.locator("#location-status")).toContainText("Starting city selected");
  await expect(page.locator("#settings-panel")).toBeHidden();
  await expect(page.locator('select[name="originChoice"]')).toHaveValue(/42\.10, 24\.70/);
  await page.getByRole("button",{name:"Show route"}).click();
  await expect(page.locator("h1")).toHaveText("PlovdivBurgas");
  expect(reverseCalls).toBe(1);
  expect(page.url()).not.toContain("42.1");
});
test("location denial leaves manual city input intact",async({page})=>{
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,"geolocation",{value:{getCurrentPosition:(_,reject)=>reject({code:1})},configurable:true});
  });
  await open(page);
  await page.getByRole("button",{name:"Settings",exact:true}).click();
  await page.getByRole("button",{name:"Use my location"}).click();
  await expect(page.locator("#location-status")).toContainText("Location permission denied");
  await expect(page.locator('input[name="origin"]')).toHaveValue("Sofia");
  await expect(page.getByRole("button",{name:"Use my location"})).toBeEnabled();
});
test("location works in City mode and handles reverse geocoder failure",async({page,context})=>{
  await context.grantPermissions(["geolocation"]);
  await context.setGeolocation({latitude:42.1,longitude:24.7});
  let fail=true;
  await page.route("https://api.bigdatacloud.net/**",route=>fail?route.fulfill({status:503}):route.fulfill({json:{city:"Plovdiv",countryCode:"BG"}}));
  await page.goto("/?city=true&origin=Sofia");
  await expect(page.locator("h1")).toHaveText("Sofia");
  await page.getByRole("button",{name:"Settings",exact:true}).click();
  await page.getByRole("button",{name:"Use my location"}).click();
  await expect(page.locator("#location-status")).toContainText("Unable to find your city");
  await expect(page.locator('input[name="origin"]')).toHaveValue("Sofia");
  fail=false;
  await page.getByRole("button",{name:"Use my location"}).click();
  await expect(page.locator('input[name="origin"]')).toHaveValue("Plovdiv");
  await page.getByRole("button",{name:"Forecast",exact:true}).click();
  await expect(page.locator("h1")).toHaveText("Plovdiv");
  await expect(page.locator("#map")).toHaveCount(0);
});


test("settings gear sits beside Share and location is inside the disclosure",async({page})=>{
  for (const width of [320,360,390,1280]) {
    await page.setViewportSize({width,height:844});
    await open(page);
    const gear=page.getByRole("button",{name:"Settings",exact:true});
    const share=page.getByRole("button",{name:"Share",exact:true});
    await expect(gear).toBeVisible();
    await expect(page.locator("#settings-panel")).toBeHidden();
    await expect(page.locator("#location-status")).toBeHidden();
    const l=await gear.boundingBox(), sh=await share.boundingBox();
    expect(l.x+l.width).toBeLessThanOrEqual(sh.x);
    expect(Math.abs((l.y+l.height/2)-(sh.y+sh.height/2))).toBeLessThan(2);
    expect(l.width).toBeGreaterThanOrEqual(44);
    expect(l.height).toBeGreaterThanOrEqual(44);
    await gear.click();
    await expect(page.getByRole("button",{name:"Use my location"})).toBeVisible();
    await gear.press("Escape");
    await expect(page.locator("#settings-panel")).toBeHidden();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1)).toBeTruthy();
    await page.getByRole("button",{name:"City",exact:true}).click();
    await expect(gear).toBeVisible();
  }
});

test("desktop trip metrics are prominent and stay responsive",async({page})=>{
  await page.setViewportSize({width:1280,height:900});
  await open(page);
  const facts=page.locator(".facts");
  await expect(facts).toBeVisible();
  expect(await facts.evaluate(el=>parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(20);
  await expect(facts).toContainText("100.0 km");
  await expect(facts).toContainText("1 h 00 min");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1)).toBeTruthy();
  await page.setViewportSize({width:390,height:844});
  expect(await facts.evaluate(el=>parseFloat(getComputedStyle(el).fontSize))).toBeLessThan(20);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+1)).toBeTruthy();
});

 test("Android city forecast uses calendar-day sections and keeps hours selectable",async({page})=>{
  await page.setViewportSize({width:360,height:800});
  await enableAndroidControls(page);
  await page.goto(androidOrigin+"/index.html?city=true&origin=Rome");
  const groups=page.locator("#track .forecast-day");
  await expect(groups).toHaveCount(2);
  const first=await groups.nth(0).locator("h3").textContent();
  const second=await groups.nth(1).locator("h3").textContent();
  expect(first).not.toBe(second);
  await groups.nth(1).locator(".stop").first().click();
  await expect(groups.nth(1).locator(".stop").first()).toHaveClass(/active/);
  await page.locator("#days").selectOption("3");
  await expect(groups).toHaveCount(3);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();
});

 test("route schematic remains usable when MapLibre is unavailable",async({page})=>{
  await page.route("**/vendor/maplibre-gl.js",r=>r.abort());
  await open(page);
  await expect(page.locator("#scene")).toHaveAttribute("data-map-engine","schematic");
  await expect(page.locator("#map-status")).toContainText("route schematic");
  await page.locator("#track .stop").last().click();
  await expect(page.locator("#scene .pin").last()).toHaveAttribute("aria-pressed","true");
});

