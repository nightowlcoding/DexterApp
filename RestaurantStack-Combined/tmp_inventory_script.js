
// â”€â”€ State â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
let ic3Products = [];
let ic3AllExpanded = false;

function ic3Safe(value) {
    return value === null || value === undefined ? '' : String(value);
}

function ic3EscJsSingleQuote(value) {
    return ic3Safe(value).replace(/\\/g, '\\\\').replace(/'/g, "\\'");
}

// â”€â”€ Tab handling â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
function ic3ShowTab(tabId, btn) {
    const tab = document.getElementById(tabId);
    if (!tab) return;
    document.querySelectorAll('.ic3-tab-content').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.ic3-tab').forEach(b => b.classList.remove('active'));
    tab.classList.add('active');
    btn.classList.add('active');
    if (tabId === 'tabSaved') ic3LoadInventoriesList();
    if (tabId === 'tabProducts') ic3DisplayProductMgmt();
    if (tabId === 'tabOrders') ic3LoadOrders();
}

// â”€â”€ Helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
function ic3GetLocationId() {
    const r = document.querySelector('input[name="ic3location"]:checked');
    return r ? r.value : '';
}
function ic3GetLocationName() {
    const r = document.querySelector('input[name="ic3location"]:checked');
    return r ? (r.dataset.name || r.value) : '';
}
function ic3SetToday() {
    const today = new Date().toISOString().split('T')[0];
    const el = document.getElementById('ic3InvDate');
    if (el) el.value = today;
}
function ic3ShowStatus(msg, type) {
    const el = document.getElementById('ic3Status');
    el.textContent = msg;
    el.className = 'ic3-status ' + type;
    el.style.display = 'block';
    setTimeout(() => { el.style.display = 'none'; }, 4000);
}

// â”€â”€ Load product library â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
function ic3LoadProducts() {
    fetch('/inventory/api/products?t=' + Date.now())
        .then(r => r.json())
        .then(data => {
            ic3Products = data.products || [];
            try {
                ic3DisplayProducts();
            } catch (err) {
                ic3ShowStatus('Inventory UI error while rendering products.', 'error');
                console.error('ic3DisplayProducts error', err);
            }
        })
        .catch(err => {
            const c = document.getElementById('ic3CategoriesContainer');
            if (c) c.innerHTML = '<div style="text-align:center;padding:40px;color:#dc3545;"><h3>Error loading products</h3><p>' + err + '</p></div>';
        });
}

// â”€â”€ Display products (Enter Inventory tab) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
function ic3DisplayProducts() {
    const container = document.getElementById('ic3CategoriesContainer');
    if (!container) return;
    container.innerHTML = '';
    if (!ic3Products.length) {
        container.innerHTML = '<div style="text-align:center;padding:40px;color:#6c757d;"><h3>No products loaded</h3><p>Add products or upload a CSV in the Manage Products tab.</p></div>';
        return;
    }
    const viewMode = document.getElementById('ic3ViewMode').value;
    const sortBy = document.getElementById('ic3SortBy').value;
    const showEdit = document.getElementById('ic3ShowEdit').checked;
    if (viewMode === 'list') {
        ic3DisplayAsList(sortBy, showEdit, container);
    } else {
        ic3DisplayAsCategorized(sortBy, showEdit, container);
    }
}

function ic3DisplayAsCategorized(sortBy, showEdit, container) {
    const order = [];
    const cats = {};
    ic3Products.forEach(p => {
        const g = p.group_name || 'OTHER';
        if (!cats[g]) { cats[g] = []; order.push(g); }
        cats[g].push(p);
    });
    if (sortBy === 'product-name') {
        order.forEach(g => cats[g].sort((a,b) => (a.name||'').localeCompare(b.name||'')));
    } else if (sortBy === 'product-number') {
        order.forEach(g => cats[g].sort((a,b) => (a.product_number||'').localeCompare(b.product_number||'')));
    }
    order.forEach(g => {
        const sec = document.createElement('div');
        sec.className = 'ic3-category-section';
        let html = '<div class="ic3-category-header">' + g.toUpperCase() + '</div>';
        html += '<table class="ic3-category-table"><thead><tr>';
        html += '<th style="width:35%">Item</th><th style="width:25%">Package</th><th style="width:15%">Qty</th>';
        if (showEdit) html += '<th style="width:25%">Actions</th>';
        html += '</tr></thead><tbody>';
        cats[g].forEach(p => {
            const productNum = ic3Safe(p.product_number);
            const safeProductNum = ic3EscJsSingleQuote(productNum);
            html += '<tr><td>' + (p.name||'') + '</td><td>' + (p.package_size||'') + '</td>';
            html += '<td><input type="number" class="ic3-qty-input" id="qty_' + productNum + '" value="0" min="0" step="0.25"></td>';
            if (showEdit) html += '<td><button class="ic3-edit-btn" onclick="ic3QuickEdit(\'' + safeProductNum + '\',\'' + ic3EscJsSingleQuote(p.id || '') + '\')">&#9999; Edit</button></td>';
            html += '</tr>';
        });
        html += '</tbody></table>';
        sec.innerHTML = html;
        container.appendChild(sec);
    });
}

function ic3DisplayAsList(sortBy, showEdit, container) {
    let prods = [...ic3Products];
    if (sortBy === 'product-name') prods.sort((a,b) => (a.name||'').localeCompare(b.name||''));
    else if (sortBy === 'product-number') prods.sort((a,b) => (a.product_number||'').localeCompare(b.product_number||''));
    else if (sortBy === 'category') prods.sort((a,b) => (a.group_name||'OTHER').localeCompare(b.group_name||'OTHER') || (a.name||'').localeCompare(b.name||''));
    const sec = document.createElement('div');
    sec.className = 'ic3-category-section';
    let html = '<div class="ic3-category-header">ALL PRODUCTS</div>';
    html += '<table class="ic3-category-table"><thead><tr>';
    html += '<th style="width:18%">Category</th><th style="width:30%">Item</th><th style="width:20%">Package</th><th style="width:12%">Qty</th>';
    if (showEdit) html += '<th style="width:20%">Actions</th>';
    html += '</tr></thead><tbody>';
    prods.forEach(p => {
        const productNum = ic3Safe(p.product_number);
        const safeProductNum = ic3EscJsSingleQuote(productNum);
        html += '<tr>';
        html += '<td><span style="background:#e9ecef;padding:2px 6px;border-radius:3px;font-size:0.75em;">' + (p.group_name||'OTHER') + '</span></td>';
        html += '<td>' + (p.name||'') + '</td><td>' + (p.package_size||'') + '</td>';
        html += '<td><input type="number" class="ic3-qty-input" id="qty_' + productNum + '" value="0" min="0" step="0.25"></td>';
        if (showEdit) html += '<td><button class="ic3-edit-btn" onclick="ic3QuickEdit(\'' + safeProductNum + '\',\'' + ic3EscJsSingleQuote(p.id || '') + '\')">&#9999; Edit</button></td>';
        html += '</tr>';
    });
    html += '</tbody></table>';
    sec.innerHTML = html;
    container.appendChild(sec);
}

function ic3FilterProducts() {
    const term = document.getElementById('ic3Search').value.toLowerCase();
    document.querySelectorAll('#ic3CategoriesContainer .ic3-category-section').forEach(sec => {
        let hasVisible = false;
        sec.querySelectorAll('tbody tr').forEach(row => {
            const show = !term || row.textContent.toLowerCase().includes(term);
            row.style.display = show ? '' : 'none';
            if (show) hasVisible = true;
        });
        sec.style.display = hasVisible ? '' : 'none';
    });
}

// â”€â”€ Save / Load inventory â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
function ic3SaveInventory() {
    const locationId = ic3GetLocationId();
    const snapshotDate = document.getElementById('ic3InvDate').value;
    if (!snapshotDate) { ic3ShowStatus('Please select a date', 'error'); return; }
    const inventory = {};
    ic3Products.forEach(p => {
        const el = document.getElementById('qty_' + p.product_number);
        if (el && parseFloat(el.value) > 0) inventory[p.product_number] = parseFloat(el.value);
    });
    fetch('/inventory/api/inventory/save', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({location_id: locationId, snapshot_date: snapshotDate, inventory})
    })
    .then(r => r.json())
    .then(d => ic3ShowStatus(d.ok ? 'Inventory saved successfully!' : ('Error: ' + d.error), d.ok ? 'success' : 'error'))
    .catch(() => ic3ShowStatus('Error saving inventory', 'error'));
}

function ic3LoadInventory() {
    const locationId = ic3GetLocationId();
    const snapshotDate = document.getElementById('ic3InvDate').value;
    if (!snapshotDate) { ic3ShowStatus('Please select a date', 'error'); return; }
    fetch('/inventory/api/inventory/' + locationId + '/' + snapshotDate)
        .then(r => r.json())
        .then(data => {
            ic3Products.forEach(p => {
                const el = document.getElementById('qty_' + p.product_number);
                if (el) el.value = 0;
            });
            (data.rows || []).forEach(row => {
                const el = document.getElementById('qty_' + row.product_number);
                if (el) el.value = row.quantity ?? 0;
            });
            ic3ShowStatus('Inventory loaded for ' + ic3GetLocationName() + ' on ' + snapshotDate, 'success');
        })
        .catch(() => ic3ShowStatus('Error loading inventory', 'error'));
}

function ic3QuickEdit(productNum, productId) {
    const p = ic3Products.find(x => x.product_number === productNum);
    if (!p) { alert('Product not found'); return; }
    const newDesc = prompt('Description:', p.name); if (newDesc === null) return;
    const newBrand = prompt('Brand:', p.brand || ''); if (newBrand === null) return;
    const newSize = prompt('Package Size:', p.package_size || ''); if (newSize === null) return;
    const newGroup = prompt('Category/Group:', p.group_name || ''); if (newGroup === null) return;
    const url = productId ? ('/inventory/api/products/' + productId) : null;
    if (!url) { ic3ShowStatus('Cannot edit: product ID missing', 'error'); return; }
    fetch(url, {
        method: 'PUT',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({name: newDesc, brand: newBrand, package_size: newSize, group_name: newGroup})
    })
    .then(r => r.json())
    .then(d => { if (d.ok) { ic3LoadProducts(); ic3ShowStatus('Product updated', 'success'); } else alert('Error: ' + d.error); })
    .catch(() => ic3ShowStatus('Error updating product', 'error'));
}

// â”€â”€ Saved Inventories tab â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
function ic3LoadInventoriesList() {
    fetch('/inventory/api/inventory/list')
        .then(r => r.json())
        .then(data => ic3DisplayInventoriesList(data.items || []))
        .catch(() => { document.getElementById('ic3InventoriesList').innerHTML = '<p style="color:#dc3545;">Error loading inventories.</p>'; });
}

function ic3DisplayInventoriesList(items) {
    const container = document.getElementById('ic3InventoriesList');
    if (!items.length) {
        container.innerHTML = '<p style="text-align:center;color:#6c757d;padding:40px;">No saved inventories found.</p>';
        return;
    }
    const byLoc = {};
    items.forEach(inv => {
        const key = inv.location_id;
        if (!byLoc[key]) byLoc[key] = {name: inv.location_name || inv.location_id, items: []};
        byLoc[key].items.push(inv);
    });
    Object.values(byLoc).forEach(loc => loc.items.sort((a,b) => b.snapshot_date.localeCompare(a.snapshot_date)));
    container.innerHTML = '';
    Object.entries(byLoc).sort((a,b) => a[1].name.localeCompare(b[1].name)).forEach(([locId, loc]) => {
        const sec = document.createElement('div');
        sec.className = 'ic3-saved-section';
        const itemsId = 'saved_loc_' + locId.replace(/[^a-z0-9]/gi,'_');
        sec.innerHTML = `
            <div class="ic3-saved-header" onclick="ic3ToggleSavedSection('${itemsId}')">
                <h3>&#128205; ${loc.name}</h3>
                <span class="ic3-saved-badge">${loc.items.length} inventories</span>
            </div>
            <div class="ic3-saved-items expanded" id="${itemsId}">
                ${loc.items.map(inv => `
                <div class="ic3-saved-item">
                    <div>
                        <span style="font-weight:600;">&#128197; ${inv.snapshot_date}</span>
                        <span style="color:#6c757d;margin-left:12px;">${inv.item_count} items</span>
                    </div>
                    <div style="display:flex;gap:8px;">
                        <button class="ic3-btn ic3-btn-primary" style="padding:6px 14px;font-size:0.88em;" onclick="ic3ViewSaved('${locId}','${inv.snapshot_date}')">&#128065; View</button>
                        <button class="ic3-btn ic3-btn-danger" style="padding:6px 14px;font-size:0.88em;" onclick="ic3DeleteSaved('${locId}','${inv.snapshot_date}')">&#128465;</button>
                    </div>
                </div>`).join('')}
            </div>`;
        container.appendChild(sec);
    });
}

function ic3ToggleSavedSection(id) {
    const el = document.getElementById(id);
    if (el) el.classList.toggle('expanded');
}

function ic3ToggleAllSections() {
    ic3AllExpanded = !ic3AllExpanded;
    document.querySelectorAll('.ic3-saved-items').forEach(el => {
        el.classList.toggle('expanded', ic3AllExpanded);
    });
}

function ic3ViewSaved(locationId, snapshotDate) {
    // Switch to Enter Inventory tab with this location+date pre-loaded
    document.querySelectorAll('input[name="ic3location"]').forEach(r => { r.checked = r.value === locationId; });
    document.getElementById('ic3InvDate').value = snapshotDate;
    document.querySelectorAll('.ic3-tab-content').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.ic3-tab').forEach(b => b.classList.remove('active'));
    document.getElementById('tabInventory').classList.add('active');
    document.querySelector('.ic3-tab').classList.add('active');
    ic3LoadInventory();
}

function ic3DeleteSaved(locationId, snapshotDate) {
    if (!confirm('Delete inventory for ' + snapshotDate + '?')) return;
    fetch('/inventory/api/inventory/delete', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({location_id: locationId, snapshot_date: snapshotDate})
    })
    .then(r => r.json())
    .then(d => { if (d.ok) ic3LoadInventoriesList(); else alert('Error: ' + d.error); })
    .catch(() => alert('Error deleting inventory'));
}

function ic3UploadInventory() {
    const file = document.getElementById('ic3UploadFile').files[0];
    if (!file) return;
    const locationId = document.getElementById('ic3UploadLoc').value;
    const date = document.getElementById('ic3UploadDate').value;
    const form = new FormData();
    form.append('file', file);
    form.append('location_id', locationId);
    if (date) form.append('inventory_date', date);
    const statusEl = document.getElementById('ic3UploadStatus');
    statusEl.style.display = 'block';
    statusEl.style.background = '#d1ecf1';
    statusEl.style.color = '#0c5460';
    statusEl.textContent = 'Uploading...';
    fetch('/inventory/api/inventory/upload', {method:'POST', body: form})
        .then(r => r.json())
        .then(d => {
            statusEl.style.background = d.ok ? '#d4edda' : '#f8d7da';
            statusEl.style.color = d.ok ? '#155724' : '#721c24';
            statusEl.textContent = d.ok ? ('Uploaded ' + (d.saved_dates_count||0) + ' date(s) successfully.') : ('Error: ' + d.error);
            if (d.ok) ic3LoadInventoriesList();
        })
        .catch(() => { statusEl.style.background='#f8d7da'; statusEl.style.color='#721c24'; statusEl.textContent='Upload failed.'; });
}

// â”€â”€ Orders tab â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
function ic3SaveOrder() {
    const vendor = document.getElementById('ic3OrdVendor').value.trim();
    const total = document.getElementById('ic3OrdTotal').value;
    const notes = document.getElementById('ic3OrdNotes').value.trim();
    fetch('/inventory/api/orders', {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({vendor, total_price: parseFloat(total)||0, notes})
    })
    .then(r => r.json())
    .then(() => { ic3LoadOrders(); document.getElementById('ic3OrdVendor').value=''; document.getElementById('ic3OrdTotal').value=''; document.getElementById('ic3OrdNotes').value=''; })
    .catch(() => alert('Error saving order'));
}

function ic3LoadOrders() {
    fetch('/inventory/api/orders')
        .then(r => r.json())
        .then(data => {
            const orders = data.orders || [];
            const c = document.getElementById('ic3OrdersContainer');
            if (!orders.length) { c.innerHTML = '<p style="color:#6c757d;text-align:center;padding:30px;">No orders logged yet.</p>'; return; }
            let html = '<table class="ic3-product-table"><thead><tr><th>Date</th><th>Vendor</th><th>Total</th><th>Notes</th></tr></thead><tbody>';
            orders.slice().reverse().forEach(o => {
                html += '<tr><td>' + (o.created_at||'').split('T')[0] + '</td><td>' + (o.vendor||'-') + '</td><td>$' + parseFloat(o.total_price||0).toFixed(2) + '</td><td>' + (o.notes||'-') + '</td></tr>';
            });
            html += '</tbody></table>';
            c.innerHTML = html;
        })
        .catch(() => { document.getElementById('ic3OrdersContainer').innerHTML = '<p style="color:#dc3545;">Error loading orders.</p>'; });
}

// â”€â”€ Manage Products tab â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
function ic3ToggleAddProduct() {
    const f = document.getElementById('ic3AddProductForm');
    f.style.display = f.style.display === 'none' ? 'block' : 'none';
}

function ic3AddProduct() {
    const name = document.getElementById('ic3NewDesc').value.trim();
    if (!name) { alert('Description is required'); return; }
    fetch('/inventory/api/products', {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({
            product_number: document.getElementById('ic3NewNum').value.trim(),
            name,
            brand: document.getElementById('ic3NewBrand').value.trim(),
            package_size: document.getElementById('ic3NewSize').value.trim(),
            group_name: document.getElementById('ic3NewGroup').value.trim()
        })
    })
    .then(r => r.json())
    .then(d => {
        if (d.ok) {
            ic3ToggleAddProduct();
            ['ic3NewNum','ic3NewDesc','ic3NewBrand','ic3NewSize','ic3NewGroup'].forEach(id => document.getElementById(id).value='');
            ic3LoadProducts();
            ic3DisplayProductMgmt();
        } else alert('Error: ' + d.error);
    })
    .catch(() => alert('Error adding product'));
}

function ic3DisplayProductMgmt() {
    if (!ic3Products.length) { ic3LoadProducts(); return; }
    const body = document.getElementById('ic3ProductMgmtBody');
    const term = (document.getElementById('ic3ProdSearch').value||'').toLowerCase();
    const rows = ic3Products.filter(p => !term || (ic3Safe(p.name) + ic3Safe(p.product_number) + ic3Safe(p.group_name)).toLowerCase().includes(term));
    body.innerHTML = rows.map((p,i) => `
        <tr>
            <td>${i+1}</td>
            <td><span style="background:#e9ecef;padding:2px 6px;border-radius:3px;font-size:0.78em;">${p.group_name||'OTHER'}</span></td>
            <td>${p.product_number||'-'}</td>
            <td>${p.name}</td>
            <td>${p.brand||'-'}</td>
            <td>${p.package_size||'-'}</td>
            <td><button class="ic3-edit-btn" onclick="ic3QuickEdit('${ic3EscJsSingleQuote(p.product_number||'')}','${ic3EscJsSingleQuote(p.id||'')}')">&#9999; Edit</button></td>
        </tr>`).join('');
}

function ic3FilterProductList() {
    ic3DisplayProductMgmt();
}

function ic3UploadProducts() {
    const file = document.getElementById('ic3ProductCSV').files[0];
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    fetch('/inventory/api/products/upload', {method:'POST', body:form})
        .then(r => r.json())
        .then(d => {
            if (d.ok) { alert('Products uploaded: added=' + (d.added||0) + ', updated=' + (d.updated||0)); ic3LoadProducts(); }
            else alert('Error: ' + d.error);
        })
        .catch(() => alert('Upload failed'));
}

// â”€â”€ Init â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
document.addEventListener('DOMContentLoaded', () => {
    ic3SetToday();
    ic3LoadProducts();
});

