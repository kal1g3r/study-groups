const fs = require('node:fs');
const path = require('node:path');
const v8ToIstanbul = require('v8-to-istanbul');
const {createCoverageMap} = require('istanbul-lib-coverage');
async function measure() {
  const script = path.resolve('src/static/app.js');
  const map = createCoverageMap({});
  for (const sample of JSON.parse(fs.readFileSync('.browser-coverage.json','utf8'))) {
    const converter = v8ToIstanbul(script, 0);
    await converter.load();
    converter.applyCoverage(sample);
    map.merge(converter.toIstanbul());
  }
  const metrics = map.getCoverageSummary().data;
  for (const metric of ['lines','branches']) console.log('Browser '+metric+': '+metrics[metric].pct+'%');
  if (typeof metrics.lines.pct !== 'number' || metrics.lines.pct < 80) process.exitCode = 1;
}
measure().catch(err=>{console.error(err.message);process.exitCode=1;});
