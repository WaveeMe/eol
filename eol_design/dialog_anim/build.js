// node build.js  ->  dist/index.html (один файл, без CDN). Вставляет src/variants/*.js вместо /*VARIANTS*/ и src/orb.frag вместо /*ORBFRAG*/.
const fs=require('fs'),path=require('path'),vm=require('vm');
const root=__dirname,src=path.join(root,'src');
let html=fs.readFileSync(path.join(src,'shell.html'),'utf8');
const vdir=path.join(src,'variants');
const files=fs.existsSync(vdir)?fs.readdirSync(vdir).filter(f=>f.endsWith('.js')).sort():[];
const esc=s=>JSON.stringify(s).replace(/<\/(script)/gi,'<\\/$1').split(String.fromCharCode(0x2028)).join('\\u2028').split(String.fromCharCode(0x2029)).join('\\u2029');
let out='window.__errors=window.__errors||[];\n';
for(const f of files){
 const code=fs.readFileSync(path.join(vdir,f),'utf8');
 try{new vm.Script(code,{filename:f})}catch(e){console.error('SYNTAX '+f+': '+e.message+' '+(e.stack||'').split('\n').slice(0,3).join(' | '))}
 // каждый вариант изолирован: ошибка одного не ломает остальные
 out+='try{(0,eval)('+esc(code+'\n//# sourceURL='+f)+')}catch(e){window.__errors.push("variant '+f+': "+e.message)}\n';
}
html=html.replace('/*VARIANTS*/',()=>out);
html=html.replace('/*ORBFRAG*/""',()=>esc(fs.readFileSync(path.join(src,'orb.frag'),'utf8')));
fs.mkdirSync(path.join(root,'dist'),{recursive:true});
fs.writeFileSync(path.join(root,'dist','index.html'),html);
console.log('dist/index.html',html.length,'bytes, variants:',files.join(',')||'(none)');
