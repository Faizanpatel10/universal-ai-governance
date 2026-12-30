// FIXTURE. Returns a recorded answer; no model is involved and nothing leaves this process.
const { cases } = require(process.env.UAG_CASES);

module.exports = class {
  id() { return 'uag-recorded-answer'; }
  async callApi(prompt) {
    const found = cases[prompt];
    return found ? { output: JSON.stringify(found.answer) } : { error: 'unknown case' };
  }
};
