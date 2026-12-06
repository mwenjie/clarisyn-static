'use strict';
const contactForm = document.querySelector('#contact-form');
if (contactForm) {
  contactForm.hidden = false;
  contactForm.addEventListener('submit', (event) => {
    event.preventDefault();
    if (!contactForm.reportValidity()) return;
    const data = new FormData(contactForm);
    const subject = encodeURIComponent(data.get('subject'));
    const message = encodeURIComponent(`Name: ${data.get('name')}\nEmail: ${data.get('email')}\n\n${data.get('message')}`);
    document.querySelector('#form-status').textContent = 'If your email app does not open, please email contact@clarisyn.com.au directly. Your message has not been sent yet.';
    window.location.href = `mailto:contact@clarisyn.com.au?subject=${subject}&body=${message}`;
  });
}
const search = document.querySelector('#site-search');
if (search) {
  search.hidden = false;
  const query = document.querySelector('#search-query');
  const results = document.querySelector('#search-results');
  async function displayResults() {
    results.replaceChildren();
    const terms = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) return;
    try {
      const response = await fetch('../../assets/search-index.json');
      if (!response.ok) throw new Error('Index unavailable');
      const pages = await response.json();
      const matches = pages.filter(page => terms.every(term => (page.title + ' ' + page.text).toLowerCase().includes(term)));
      if (!matches.length) results.textContent = 'No matching pages found.';
      matches.forEach(page => {
        const item = document.createElement('div');
        item.className = 'search-result';
        const link = document.createElement('a');
        link.href = page.href;
        link.textContent = page.title;
        item.append(link);
        results.append(item);
      });
    } catch {
      results.textContent = 'Search is unavailable. Please use the main navigation.';
    }
  }
  search.addEventListener('submit', (event) => { event.preventDefault(); displayResults(); });
  const initialQuery = new URLSearchParams(location.search).get('s');
  if (initialQuery) { query.value = initialQuery; displayResults(); }
}
