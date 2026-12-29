// Playwright reporter: how often each test opened a page. Playwright's JSON report does not say, so a
// test that never used a browser would look like a browser test. live_validation.py adds it to a run.
const { writeFileSync } = require('node:fs');

const opens = (steps) => steps.reduce((sum, step) => sum + opens(step.steps)
  + (step.category === 'pw:api' && /^(Navigate|Set content)/.test(step.title) ? 1 : 0), 0);

module.exports = class {
  pages = {};

  onTestEnd(test, result) {
    const [, project, ...titles] = test.titlePath();
    this.pages[[`[${project}]`, ...titles].join(' › ')] = opens(result.steps);
  }

  onEnd() {
    writeFileSync(process.env.UAG_BROWSER_LOG, JSON.stringify(this.pages));
  }

  printsToStdio() {
    return false;
  }
};
