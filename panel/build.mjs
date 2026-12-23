import {fileURLToPath} from 'node:url';
import {build} from 'esbuild';
import {readFileSync,writeFileSync,readdirSync} from 'node:fs';
process.chdir(fileURLToPath(new URL('.',import.meta.url)));
const result=await build({absWorkingDir:process.cwd(),entryPoints:['main.js'],bundle:true,write:false,minify:true,format:'iife',target:'es2022',legalComments:'inline',metafile:true});
const packages=new Set(Object.keys(result.metafile.inputs).map(p=>p.match(/^node_modules\/(?:@[^/]+\/)?[^/]+/)?.[0]).filter(Boolean));
const notices=[...packages].map(p=>{
 const file=readdirSync(p).find(name=>/^LICENSE(\.\w+)?$/i.test(name));
 if(!file)throw Error('Missing license: '+p);
 return p.slice(13)+'\n'+readFileSync(p+'/'+file,'utf8');
});
writeFileSync('THIRD_PARTY.txt',notices.join('\n\n').replace(/\r\n/g,'\n').replace(/[ \t]+$/gm,''));
const html=readFileSync('index.html','utf8').replace('/* STYLES */',()=>readFileSync('style.css','utf8')).replace('/* APP */',()=>result.outputFiles[0].text.replace(/<\/script/gi,'<\\/script'));
writeFileSync('app.html',html.replace(/\r\n/g,'\n'));
