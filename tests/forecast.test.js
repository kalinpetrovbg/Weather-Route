import { test } from "node:test";
import assert from "node:assert/strict";
import { drivingRisk } from "../dashboard.js";
import { get, routePoints, condition, reading, validateForecast, roundTemperature } from "../demo.js";
const keys = ["temperature_2m","apparent_temperature","relative_humidity_2m","precipitation_probability","wind_speed_10m","weather_code","precipitation","wind_gusts_10m","visibility","snowfall"];
const report = (time = [0,3600,7200], timezone = "UTC") => ({timezone,hourly:{time,...Object.fromEntries(keys.map(k => [k,time.map((_,i)=>i)]))}});
test("nearest hour and earlier tie", () => {
  const r = report();
  assert.equal(reading(r,1800)["°C"],0);
  assert.equal(reading(r,1801)["°C"],1);
});
test("missing hours are not fabricated", () => {
  const r = report([0,7200,10800]);
  validateForecast(r);
  assert.throws(()=>reading(r,3600),/range/);
  assert.equal(reading(r,7200)["°C"],1);
});
test("forecast horizon boundaries", () => {
  assert.throws(()=>reading(report(),9001),/range/);
  assert.equal(reading(report(),9000)["°C"],2);
});
test("DST spring forward uses location timezone", () => {
  const t = Date.parse("2026-03-29T01:00:00Z")/1000;
  assert.match(reading(report([t],"Europe/Sofia"),t)["Час"],/04:00/);
});
test("null data remains unknown, not zero", () => {
  const r = report();
  r.hourly.precipitation_probability[0]=null;
  validateForecast(r);
  assert.equal(reading(r,0)["Валеж %"],null);
});
test("malformed forecasts rejected", () => {
  assert.throws(()=>validateForecast(report([0,0])),/data/);
  const r = report(); r.hourly.weather_code.pop();
  assert.throws(()=>validateForecast(r),/data/);
  assert.throws(()=>validateForecast(report([0],"Not/AZone")),/data/);
});
test("weather code groups, unknown codes", () => {
  for(const [code,label] of [[0,"Ясно"],[48,"Мъгла"],[57,"Леден дъжд"],[82,"Дъжд"],[86,"Сняг"],[99,"Буря"],[4,"—"],[null,"—"]])
    assert.equal(condition(code),label);
});
const leg = (duration=3600) => ({duration,distance:2000,annotation:{duration:[duration/2,duration/2],distance:[1000,1000]}});
const route = {geometry:{coordinates:[[1,1],[2,2],[3,3],[4,4],[5,5]]},legs:[leg(),leg(5400)]};
const places = [{name:"A"},{name:"B"},{name:"C"}];
test("multi-leg route keeps waypoint once and cumulative ETA",()=>{
  const points=routePoints(route,places);
  assert.equal(points.filter(p=>p.name==="B").length,1);
  assert.equal(points.find(p=>p.name==="B").elapsed,3600);
  assert.equal(points.at(-1).elapsed,9000);
  assert.deepEqual(points.at(-1).pos,[5,5]);
});
test("short and long legs have bounded sampling",()=>{
  for(const duration of [30,86400]){
    const points=routePoints({geometry:{coordinates:[[1,1],[2,2],[3,3]]},legs:[leg(duration)]},places.slice(0,2));
    assert.ok(points.length>=2 && points.length<=10);
    assert.equal(points.at(-1).elapsed,duration);
  }
});
test("invalid route annotation and geometry rejected",()=>{
  assert.throws(()=>routePoints({...route,legs:[leg(0),leg()]},places),/route/);
  assert.throws(()=>routePoints({...route,geometry:{coordinates:[[1,1]]}},places),/route/);
});
test("transient failure retries once and caches success",async()=>{
  let calls=0;
  const mock=async()=> ++calls===1 ? {ok:false,status:503} : {ok:true,json:async()=>({ok:true})};
  assert.deepEqual(await get("https://test.invalid/retry",{},60,mock),{ok:true});
  await get("https://test.invalid/retry",{},60,mock);
  assert.equal(calls,2);
});
test("429 is not retried or cached",async()=>{
  let calls=0; const mock=async()=>{calls++;return {ok:false,status:429};};
  await assert.rejects(get("https://test.invalid/rate",{},60,mock),/rate/);
  assert.equal(calls,1);
  await assert.rejects(get("https://test.invalid/rate",{},60,mock),/rate/);
  assert.equal(calls,2);
});
test("network failure bounded, invalid JSON rejected",async()=>{
  let calls=0;
  await assert.rejects(get("https://test.invalid/network",{},60,async()=>{calls++;throw Error("offline");}),/unavailable/);
  assert.equal(calls,2);
  await assert.rejects(get("https://test.invalid/json",{},60,async()=>({ok:true,json:async()=>{throw Error("invalid");}})),/data/);
});

test("whole degrees: half away from zero, no negative zero", () => {
  for (const [value, expected] of [[0,0],[0.1,0],[0.4,0],[0.49,0],[0.5,1],[0.7,1],[1.49,1],[1.5,2],[2.5,3],[10.4,10],[10.5,11],[-0.1,0],[-0.4,0],[-0.49,0],[-0.5,-1],[-0.7,-1],[-1.49,-1],[-1.5,-2],[-2.5,-3],[-10.4,-10],[-10.5,-11],[0.49999999999999994,0],[-0.49999999999999994,0]]) {
    assert.equal(roundTemperature(value), expected, String(value));
    assert.ok(Number.isInteger(roundTemperature(value)));
    assert.ok(!Object.is(roundTemperature(value), -0));
  }
  assert.equal(roundTemperature(null), null);
});
test("forecast rounds both temperatures, preserves missing values and other metrics", () => {
  const r = report();
  r.hourly.temperature_2m[0] = -2.5;
  r.hourly.apparent_temperature[0] = 0.49;
  r.hourly.wind_speed_10m[0] = 12.7;
  assert.equal(reading(r, 0)["°C"], -3);
  assert.equal(reading(r, 0)["Усеща се °C"], 0);
  assert.equal(reading(r, 0)["Вятър км/ч"], 12.7);
  r.hourly.temperature_2m[0] = null;
  assert.equal(reading(r, 0)["°C"], null);
});

test("high rain probability alone is not a driving hazard", () => {
  const row = { weatherCode:3, rawTemperature:11, precipitation:0, windGusts:25, visibility:10000, snowfall:0, "Вятър км/ч":16.8, "Валеж %":65 };
  assert.equal(drivingRisk(row).level,0);
  assert.equal(drivingRisk({...row,"Валеж %":100}).level,0);
  assert.equal(drivingRisk({...row,precipitation:3}).level,1);
  assert.equal(drivingRisk({...row,precipitation:8}).level,2);
  assert.equal(drivingRisk({...row,weatherCode:95}).level,3);
  assert.equal(drivingRisk({...row,weatherCode:66}).level,3);
  assert.equal(drivingRisk({...row,visibility:150}).level,2);
  assert.equal(drivingRisk({...row,windGusts:95}).level,3);
  assert.equal(drivingRisk({...row,rawTemperature:0.5,precipitation:0.1}).level,2);
  assert.equal(drivingRisk({...row,rawTemperature:-5}).level,0);
  assert.equal(drivingRisk({...row,visibility:null}).level,-1);
  assert.equal(drivingRisk({...row,visibility:null,weatherCode:95}).level,3);
  assert.ok(drivingRisk({...row,precipitation:8}).reasons.includes("Heavy precipitation"));
});
