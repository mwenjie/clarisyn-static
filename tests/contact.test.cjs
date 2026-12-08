'use strict';
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const { test } = require('node:test');
const assert = require('node:assert/strict');
const source = readFileSync('assets/contact.js', 'utf8');

function setup(fetch, valid = true) {
    const status = { textContent: '' };
    const button = { disabled: false };
    const subject = { value: '' };
    let handler, reset = false;
    const values = { name: 'Example', email: 'client@example.invalid', subject: 'Engineering', message: 'Example request', website: '' };
    const form = {
        action: 'https://clarisyn.com.au/api/contact',
        elements: { namedItem: () => subject },
        querySelector: () => button,
        reportValidity: () => valid,
        addEventListener: (event, fn) => { handler = fn; },
        reset: () => { reset = true; }
    };
    runInNewContext(source, {
        document: { querySelector: id => id === '#clarisyn-contact-form' ? form : status },
        window: { location: { search: '?subject=Azure%20Migration' } },
        URLSearchParams, AbortSignal,
        FormData: class { [Symbol.iterator]() { return Object.entries(values)[Symbol.iterator](); } },
        fetch
    });
    return { status, button, subject, get reset() { return reset; }, submit: () => handler({ preventDefault() {} }) };
}

test('service subject is prefilled and successful submission resets form', async () => {
    let request;
    const app = setup(async (url, init) => {
        request = { url, init };
        return { ok: true, json: async () => ({ ok: true, message: 'Thank you.' }) };
    });
    assert.equal(app.subject.value, 'Azure Migration');
    await app.submit();
    assert.equal(request.url, 'https://clarisyn.com.au/api/contact');
    assert.equal(request.init.method, 'POST');
    assert.equal(JSON.parse(request.init.body).email, 'client@example.invalid');
    assert.equal(app.status.textContent, 'Thank you.');
    assert.equal(app.reset, true);
    assert.equal(app.button.disabled, false);
});

test('server failure retains form fields and displays helpful message', async () => {
    const app = setup(async () => ({ ok: false, json: async () => ({ error: 'Please wait before trying again.' }) }));
    await app.submit();
    assert.equal(app.reset, false);
    assert.equal(app.status.textContent, 'Please wait before trying again.');
    assert.equal(app.button.disabled, false);
});

test('network failure does not claim message delivery', async () => {
    const app = setup(async () => { throw new Error('network unavailable'); });
    await app.submit();
    assert.match(app.status.textContent, /could not be confirmed as sent/);
    assert.equal(app.reset, false);
});

test('invalid form never submits', async () => {
    const app = setup(async () => { throw new Error('must not be called'); }, false);
    await app.submit();
    assert.equal(app.status.textContent, '');
});
