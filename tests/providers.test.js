import {test} from "node:test";
import assert from "node:assert/strict";
import {createProviders, get, forecastFields, osrmRouter, openMeteoWeather, openMeteoGeocoder} from "../providers.js";
import {plan} from "../demo.js";

const cities = [
  {name:"Rome", latitude:41.9, longitude:12.5, timezone:"Europe/Rome", country_code:"IT"},
  {name:"Munich", latitude:48.14, longitude:11.58, timezone:"Europe/Berlin", country_code:"DE"},
];
const places = cities.map(p => ({name:p.name, pos:[p.longitude,p.latitude], zone:p.timezone}));
const report = (time = [0,3600]) => ({
  timezone:"UTC", hourly:{time,...Object.fromEntries(forecastFields.map(k=>[k,time.map(()=>0)]))}
});
function osrmRoute(duration, distance) {
  return {duration,distance,geometry:{coordinates:places.map(p=>p.pos)},
    legs:[{duration,distance,annotation:{duration:[duration],distance:[distance]}}]};
}
test("routing requests alternatives on journeys over 100 km without imposing a cap", async()=>{
  const adapter = osrmRouter(async(url, params, ttl)=>{
    assert.match(url,/12\.5,41\.9;11\.58,48\.14$/);
    assert.equal(params.alternatives,true);
    assert.equal(params.annotations,"duration,distance");
    assert.equal(ttl,3600);
    return {routes:[osrmRoute(36000,920000),osrmRoute(39600,990000)]};
  });
  const result = await adapter.alternatives(places);
  assert.equal(result.length,2);
  assert.deepEqual(result.map(r=>r.distance),[920000,990000]);
  assert.deepEqual(result.map(r=>r.points.at(-1).elapsed),[36000,39600]);
  assert.deepEqual(result[0].path,places.map(p=>p.pos));
});
test("routing keeps one real alternative and rejects invalid responses",async()=>{
  assert.equal((await osrmRouter(async()=>({routes:[osrmRoute(36000,920000)]})).alternatives(places)).length,1);
  await assert.rejects(osrmRouter(async()=>({routes:[]})).alternatives(places),/route/);
  await assert.rejects(osrmRouter(async()=>({routes:[osrmRoute(36000,null)]})).alternatives(places),/route/);
  await assert.rejects(osrmRouter(async()=>{assert.fail("same place must not query service")}).alternatives([places[0],places[0]]),/same/);
});
test("geocoder maps valid places and passes language, country, count and cancellation",async()=>{
  const signal = new AbortController().signal;
  const adapter = openMeteoGeocoder(async(url, params, ttl, transport, actualSignal)=>{
    assert.match(url,/geocoding-api/);
    assert.deepEqual(params,{name:"Rome",count:100,language:"en",countryCode:"IT"});
    assert.equal(ttl,86400);
    assert.equal(actualSignal,signal);
    return {results:[{...cities[0],population:100},null,{...cities[1],latitude:100},{...cities[1],timezone:null}]};
  });
  const results = await adapter.search("Rome",{count:100,language:"en",countryCode:"IT",signal});
  assert.equal(results.length,1);
  assert.equal(results[0].name,"Rome");
  assert.equal(results[0].country_code,"IT");
  assert.ok(!("population" in results[0]));
});
test("aborted interactive lookup does not send a request",async()=>{
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(get("https://test.invalid/cancel",{},60,async()=>assert.fail("must not fetch"),controller.signal),{name:"AbortError"});
});
test("weather deduplicates and batches locations; preserves nullable fields",async()=>{
  const counts=[];
  const points=Array.from({length:11},(_,i)=>({pos:[i,40]}));
  const adapter=openMeteoWeather(async(url, params)=>{
    assert.match(url,/\/v1\/forecast$/);
    assert.deepEqual(params.hourly,forecastFields);
    assert.equal(params.forecast_days,7);
    assert.equal(params.timeformat,"unixtime");
    counts.push(params.latitude.length);
    const r=report();r.hourly.snowfall[0]=null;
    return params.latitude.length===1 ? r : params.latitude.map(()=>r);
  });
  const reports=await adapter.hourly([...points,points[0]]);
  assert.deepEqual(counts,[10,1]);
  assert.equal(reports.size,11);
  assert.equal(reports.get("0,40").hourly.snowfall[0],null);
});
test("weather rejects short or malformed batch responses",async()=>{
  await assert.rejects(openMeteoWeather(async()=>report()).hourly(places),/data/);
  const malformed=report();delete malformed.hourly.visibility;
  await assert.rejects(openMeteoWeather(async()=>malformed).hourly([places[0]]),/data/);
});
test("planner can switch just routing adapter while constructing ETA and weather rows",async()=>{
  const start=Math.floor(Date.now()/3600000)*3600-3600;
  const time=Array.from({length:168},(_,i)=>start+i*3600);
  const geocoding={search:async name=>cities.filter(p=>p.name===name)};
  const weather={hourly:async points=>new Map(points.map(p=>[String(p.pos),report(time)]))};
  const providers=createProviders({geocoding,weather,request:async()=>assert.fail("no external request")});
  const routing={alternatives:async matched=>{
    assert.deepEqual(matched,places);
    const path=matched.map(p=>p.pos);
    return [{distance:920000,duration:36000,path,points:matched.map((p,i)=>({...p,elapsed:i*36000}))}];
  }};
  const switched=createProviders({...providers,routing});
  assert.equal(switched.geocoding,providers.geocoding);
  assert.equal(switched.weather,providers.weather);
  const d={origin:"Rome",destination:"Munich",via1:"",via2:"",alt:2,depart:0};
  await plan(d,switched);
  assert.equal(d.options.length,1);
  assert.equal(d.alt,0);
  assert.equal(d.distance,"920.0");
  assert.equal(d.rows.at(-1).timestamp-d.rows[0].timestamp,36000);
  assert.deepEqual(d.path,places.map(p=>p.pos));
  const city={origin:"Rome",city:true};
  await plan(city,createProviders({geocoding,weather,routing:{alternatives:async()=>assert.fail("city needs no routes")}}));
  assert.ok(city.rows.length>=119);
});
