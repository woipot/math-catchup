const fs=require('node:fs');
const systemChrome='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
function executablePath(){
 return process.env.CHROMIUM_EXECUTABLE||(process.platform==='darwin'&&fs.existsSync(systemChrome)?systemChrome:undefined);
}
module.exports={executablePath};
// Shared by the QA scripts and the shell runner; no download when Chrome exists.
if(require.main===module)process.stdout.write(executablePath()||'');
