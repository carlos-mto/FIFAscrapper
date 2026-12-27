// Applies a select as soon as it changes. Without this the submit button does the same.
for (const select of document.querySelectorAll('form[data-autosubmit] > label select')) {
    let byKeyboard = false;
    let pending = false;
    const apply = () => {
        sessionStorage.setItem('focus', select.id);
        select.form.requestSubmit();
    };
    // Arrowing through a closed select fires "change" at every step, so from the keyboard wait for Enter.
    select.addEventListener('pointerdown', () => { byKeyboard = false; });
    select.addEventListener('keydown', event => {
        if (event.key !== 'Enter') byKeyboard = true;
        else if (pending) apply();
    });
    select.addEventListener('change', () => {
        if (byKeyboard) pending = true;
        else apply();
    });
}

// Give the focus back to the select that reloaded the page.
const focused = sessionStorage.getItem('focus');
if (focused) {
    sessionStorage.removeItem('focus');
    document.getElementById(focused)?.focus({ preventScroll: true });
}
