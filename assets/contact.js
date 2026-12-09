'use strict';
const form = document.querySelector('#clarisyn-contact-form');
if (form) {
    const status = document.querySelector('#contact-form-status');
    const submit = form.querySelector('button[type="submit"]');
    const subject = new URLSearchParams(window.location.search).get('subject');
    if (subject) form.elements.namedItem('subject').value = subject.slice(0, 180).replace(/[\r\n]/g, ' ');
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!form.reportValidity() || submit.disabled) return;
        submit.disabled = true;
        status.textContent = 'Sending your message…';
        try {
            const body = Object.fromEntries(new FormData(form));
            const response = await fetch(form.action, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
                credentials: 'same-origin',
                signal: AbortSignal.timeout(35000)
            });
            const result = await response.json();
            if (!response.ok || result.ok !== true) {
                status.textContent = result.error || 'Your message could not be sent. Please email us directly.';
                return;
            }
            form.reset();
            status.textContent = result.message;
        } catch (error) {
            status.textContent = 'Your message could not be confirmed as sent. Please try again or email contact@clarisyn.com.au directly.';
        } finally {
            submit.disabled = false;
        }
    });
}
