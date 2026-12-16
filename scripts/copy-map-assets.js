import {mkdir,copyFile} from "node:fs/promises";
const root=new URL("../",import.meta.url);
await mkdir(new URL("vendor/",root),{recursive:true});
for(const name of ["maplibre-gl.js","maplibre-gl.css"]) {
  await copyFile(new URL("node_modules/maplibre-gl/dist/"+name,root),new URL("vendor/"+name,root));
}
for (const name of ["LICENSE.txt","LICENSE","LICENSE.md"]) {
  try {await copyFile(new URL("node_modules/maplibre-gl/"+name,root),new URL("vendor/maplibre-LICENSE.txt",root));break;}
  catch(e){if(e.code!=="ENOENT" || name==="LICENSE.md") throw e;}
}
