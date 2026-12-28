// Bundle assets and measured frames into a standalone file without a server or CDN.
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');

function build(folder, output) {
  if (!folder || process.argv.length > 4) {
    throw Error('用法：node build.cjs <rerun 输出目录> [预览.html]');
  }
  const target = path.resolve(output || path.join(folder, 'OpenHand.html'));
  let buildSync;
  try {
    ({ buildSync } = require('esbuild'));
    require.resolve('three');
  } catch (e) {
    throw Error('请按 viewer/README.md 在 viewer 目录安装 esbuild 和 three。');
  }
  const read = file => fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '');
  const data = name => JSON.parse(read(path.join(folder, name + '.json')));
  const { parts, instances } = data('assembly');
  const poses = data('poses');
  const { example, frames, link_mm, video_sha256 } = data('record');
  const video = fs.readFileSync(path.join(__dirname, '..', 'OpenHand_Grab6s.mp4'));
  const digest = createHash('sha256').update(video).digest('hex');
  if (digest !== video_sha256 || digest !== '09959eab47e8d8ae2eb81b7afcb7a5882d559165871c352fc823c5bf8fcb5e00') {
    throw Error('请使用随包原片及其对应的复现结果。');
  }

  if (example !== 'OpenHand' || !Number.isFinite(link_mm) || link_mm <= 0 ||
      parts.length !== 35 || instances.length !== 139 || frames !== 180 ||
      poses.length !== frames || poses.some((p, i) => p.frame !== i ||
        ![p.alpha, p.beta, p.roll, p.pitch, p.yaw, ...p.origin, ...p.ballXY,
          p.ballRadius, p.scale].every(Number.isFinite) || p.scale <= 0)) {
    throw Error('请提供同一次 OpenHand 复现生成的完整参数和姿态。');
  }
  const reference = instances.find(i => i.part.startsWith('P01_'));
  const palm = parts.find(p => p.name === reference?.part);
  if (!palm || Math.abs(palm.depth / link_mm - 51 / 70) > 1e-7) {
    throw Error('掌托与轴距比例不符，请检查装配和记录是否来自同一输出目录。');
  }
  const bundle = buildSync({
    absWorkingDir: __dirname, entryPoints: ['viewer.js'], write: false,
    bundle: true, minify: true, legalComments: 'inline',
    nodePaths: [path.resolve(path.dirname(require.resolve('three')), '../..')],
    supported: { 'inline-script': false }, target: 'es2020'
  }).outputFiles[0].text;
  const license = [
    read(path.join(__dirname, '..', 'OpenHand-LICENSE.txt')),
    read(path.resolve(path.dirname(require.resolve('three')), '..', 'LICENSE'))
  ].join('\n\n');
  // JSON remains data even if an input field contains an HTML end tag.
  const tracked = fs.existsSync(path.join(folder, 'points.json'));
  const marks = tracked ? data('points').map(p => [p.A,p.C]) : poses.map(p => p.fit.slice(0,2));
  if (marks.length !== frames || marks.some(pair => pair.length !== 2 ||
      pair.some(pt => !Array.isArray(pt) || pt.length !== 2 || !pt.every(Number.isFinite)))) {
    throw Error('螺钉标注数据不完整。');
  }
  const payload = JSON.stringify({ parts, instances, poses, link_mm, marks, tracked }).replace(/</g, '\\u003c');
  const html = read(path.join(__dirname, 'screen.htm')).replace('__BUNDLE__', () =>
    '<video preload="auto" playsinline muted id="clip" hidden src="data:video/mp4;base64,' + video.toString('base64') + '"></video>\n' +
    '<script type="application/json" id="scene">' + payload + '</script>\n' +
    '<script>' + bundle + '</script>\n<!--\n' + license.replace(/-->/g, '--&gt;') + '\n-->');
  if (!/\.html?$/i.test(target)) throw Error('目标文件需使用 .html 或 .htm 后缀。');
  fs.writeFileSync(target, html, { flag: 'wx' });
  console.log(target);
}

try {
  build(process.argv[2], process.argv[3]);
} catch (e) {
  console.error(e.code === 'EEXIST' ? '输出文件已存在，请另选文件名。' : e.message);
  process.exitCode = 1;
}
