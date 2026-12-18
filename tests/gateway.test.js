import {test} from "node:test";
import assert from "node:assert/strict";
import {createConfiguredProviders, gatewayRouter, gatewayWeather, gatewayTransport, forecastFields} from "../providers.js";
import {plan} from "../demo.js";
const origin="https://api.weatherroute.kalin-petrov.com";
const places=[{name:"Rome",pos:[12.5,41.9]},{name:"Munich",pos:[11.58,48.14]}];
const cities=places.map((p,i)=>({name:p.name,longitude:p.pos[0],latitude:p.pos[1],timezone:i?"Europe/Berlin":"Europe/Rome"}));
const caps={apiVersion:"1",geocoding:"geonames",routing:"tomtom-orbis",weather:"open-meteo-development",maxForecastDays:7,maxForecastPointsPerRequest:10};
function route(distance=920000,duration=36000) {
  return {provider:"tomtom-orbis",distance,duration,path:places.map(p=>p.pos),points:places.map((p,i)=>({...p,elapsed:i*duration,pathIndex:i,etaInterpolated:false})),etaMethod:"provider-progress-with-geometry-interpolation",maxProgressGapSeconds:duration};
}
function forecast() {
  const start=Math.floor(Date.now()/3600000)*3600-3600;
  const time=Array.from({length:168},(_,i)=>start+i*3600);
  return {provider:"open-meteo-development",timezone:"Europe/Rome",hourly:{time,...Object.fromEntries(forecastFields.map(k=>[k,time.map(()=>k==="snowfall"?null:10)]))}};
}
function response(body,status=200){return {ok:status===200,status,json:async()=>body};}
test("default shipped client makes no requests to undeployed gateway",()=>{
  const result=createConfiguredProviders(undefined,()=>assert.fail("no gateway call"));
  assert.equal(result.routing.id,"osrm");
  assert.equal(result.weather.id,"open-meteo");
});
test("shared planner uses gateway contracts without secrets, preserves alternatives and selected departure",async()=>{
  const calls=[];
  const services=createConfiguredProviders({origin,geocoding:true,routing:true,weather:true},async(url,opts)=>{
    calls.push({url,opts});
    assert.equal(opts.credentials,"omit");
    assert.equal(opts.redirect,"error");
    assert.equal(opts.headers?.Authorization,undefined);
    assert.ok(url.startsWith(origin));
    if(url.endsWith("capabilities")) return response(caps);
    const body=JSON.parse(opts.body);
    if(url.endsWith("geocode")) {
      assert.equal(body.language,"en");
      return response({provider:"geonames",results:cities.filter(p=>p.name===body.name)});
    }
    if(url.endsWith("routes")) {
      assert.deepEqual(body.places,places);
      assert.equal(body.maxAlternatives,2);
      assert.ok(body.depart>Date.now()/1000);
      return response({provider:"tomtom-orbis",routes:[route(),route(1040000,42000)]});
    }
    return response({provider:"open-meteo-development",days:7,reports:body.points.map(pos=>({pos,report:forecast()}))});
  });
  const d={origin:"Rome",destination:"Munich",via1:"",via2:"",alt:1,depart:Math.floor(Date.now()/1000)+3600};
  await plan(d,services);
  assert.equal(d.distance,"1040.0");
  assert.equal(d.routingProvider,"tomtom-orbis");
  assert.equal(d.rows.at(-1).timestamp-d.rows[0].timestamp,42000);
  assert.equal(d.rows[0].snowfall,null);
  assert.equal(calls.filter(c=>c.url.endsWith("capabilities")).length,1);
});
test("gateway forecast batches and verifies exact aligned coordinates",async()=>{
  const sizes=[];
  const points=Array.from({length:21},(_,i)=>({pos:[i,42]}));
  const service=gatewayWeather(async(_,body)=>{
    sizes.push(body.points.length);
    return {provider:"open-meteo-development",days:7,reports:body.points.map(pos=>({pos,report:forecast()}))};
  });
  const reports=await service.hourly([...points,points[0]]);
  assert.deepEqual(sizes,[10,10,1]);assert.equal(reports.size,21);
  const bad=gatewayWeather(async()=>({provider:"open-meteo-development",days:7,reports:[{pos:[0,0],report:forecast()}]}));
  await assert.rejects(bad.hourly([points[0]]),/data/);
});
test("reject three-day downgrade before spending forecast quota",async()=>{
  let n=0;
  const s=createConfiguredProviders({origin,weather:true},async()=>{
    n++;
    return response({...caps,weather:"weatherapi",maxForecastDays:3});
  });
  await assert.rejects(s.weather.hourly(places),/plan/);
  assert.equal(n,1);
});
test("gateway route retains 5500 km result without distance restriction, rejects malformed progress",async()=>{
  const good=route(5500000,200000);
  const r=gatewayRouter(async()=>({provider:"tomtom-orbis",routes:[good]}));
  assert.equal((await r.alternatives(places))[0].distance,5500000);
  const bad=structuredClone(good);bad.points[1].pathIndex=0;
  await assert.rejects(gatewayRouter(async()=>({provider:"tomtom-orbis",routes:[bad]})).alternatives(places),/route/);
});
test("gateway quota error does not retry or fall back",async()=>{
  let n=0;
  const call=gatewayTransport(origin,async()=>{n++;return response({detail:{code:"quota"}},429)});
  await assert.rejects(call("/v1/routes",{}),/quota/);
  assert.equal(n,1);
  assert.throws(()=>gatewayTransport("http://insecure.example"),/configuration/);
});
test("gateway disabled capability makes no vendor call",async()=>{
  let n=0;
  const s=createConfiguredProviders({origin,routing:true},async()=>{n++;return response({...caps,routing:"disabled"});});
  await assert.rejects(s.routing.alternatives(places),/disabled/);
  assert.equal(n,1);
});
