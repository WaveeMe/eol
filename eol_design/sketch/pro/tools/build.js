// node build.js [outfile]  — собирает pro/index.html из template.html + shaders/vNN_*.frag
// Первая строка шейдера: // title: Название | desc: описание
const fs=require('fs'),path=require('path');
const root=path.join(__dirname,'..');
const files=fs.readdirSync(path.join(root,'shaders')).filter(f=>/^v(0[1-9]|[1-9]\d)_.*\.frag$/.test(f)).sort();
const list=files.map(f=>{const src=fs.readFileSync(path.join(root,'shaders',f),'utf8');
 const m=src.match(/^\/\/\s*title:\s*(.*?)\s*\|\s*desc:\s*(.*)$/m);
 return {id:f,title:m?m[1]:f,desc:m?m[2]:'',src}});
const html=fs.readFileSync(path.join(root,'template.html'),'utf8').replace('/*SHADERS*/[]',()=>JSON.stringify(list));
fs.writeFileSync(process.argv[2]||path.join(root,'index.html'),html);
console.log('built',list.length,'variants');
