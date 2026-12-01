const { test } = require('node:test');
const assert = require('node:assert/strict');

const eas = require('./eas.json');
const app = require('./app.json').expo;
const dependencies = require('./package.json').dependencies;

test('store iOS profiles use the Xcode 27 image', () => {
  for (const profile of ['production', 'testflight', 'iphone-readiness']) {
    assert.equal(eas.build[profile].ios.image, 'macos-tahoe-26.6-xcode-27.0');
  }
});

test('SDK 57 iOS builds enable the scene lifecycle', () => {
  assert.equal(dependencies.expo, '^57');
  assert.equal(dependencies['expo-build-properties'], '~57.0.24');
  assert.ok(app.plugins.some(([name, options]) =>
    name === 'expo-build-properties' && options.ios.enableSceneSupport === true));
});

test('iOS build number advances beyond the uploaded build 188', () => {
  assert.equal(app.ios.buildNumber, '189');
});