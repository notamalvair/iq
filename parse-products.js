const fs = require('fs');
const path = require('path');

const productsPath = path.join(__dirname, 'raw', '_transformed', 'products.jsonl');
const FALLBACK_IMG = 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><rect fill="%23f5f5f7" width="200" height="200"/><text x="50%" y="50%" dominant-baseline="middle" text-anchor="middle" fill="%23aaa" font-size="14">Нет фото</text></svg>';

const COLOR_NAMES = [
    'desert titanium', 'natural titanium', 'white titanium', 'black titanium', 'blue titanium',
    'space black', 'space gray', 'space grey', 'midnight', 'starlight', 'rose gold',
    'sky blue', 'jet black', 'silver shadow', 'cobalt violet', 'cosmic orange', 'deep blue',
    'mist blue', 'iceblue', 'silver', 'gold', 'pink', 'blue', 'green', 'purple', 'yellow',
    'red', 'orange', 'brown', 'cream', 'lavender', 'lilac', 'sage', 'teal', 'mint', 'white',
    'black', 'gray', 'navy', 'ultramarine', 'cherry', 'coral', 'graphite', 'olive', 'lime'
];

const COLOR_MAP = {
    'black': '#1C1C1E', 'white': '#FFFFFF', 'silver': '#E3E4E5', 'gray': '#8E8E93',
    'space gray': '#4A4A4A', 'space grey': '#4A4A4A', 'space black': '#1C1C1E',
    'midnight': '#2C333A', 'starlight': '#F5F0E8', 'gold': '#E8C568', 'rose gold': '#F5C6C8',
    'pink': '#F5C6C8', 'blue': '#3B82F6', 'sky blue': '#87CEEB', 'green': '#C3E3C2',
    'purple': '#A89EC8', 'yellow': '#F5E58E', 'red': '#FF3B30', 'orange': '#E88A3A',
    'brown': '#B3A68C', 'cream': '#FFFDD0', 'lavender': '#E6D5F5', 'lilac': '#C8A2C8',
    'sage': '#BCB88A', 'teal': '#008080', 'ultramarine': '#120A8F', 'mint': '#98FF98',
    'desert titanium': '#B3A68C', 'natural titanium': '#D4C9B8', 'white titanium': '#F2F1EB',
    'black titanium': '#1C1C1E', 'blue titanium': '#3B3B40', 'cosmic orange': '#FF6B35',
    'deep blue': '#1B3B6F', 'mist blue': '#A7C7E7', 'cobalt violet': '#8A2BE2',
    'silver shadow': '#C0C0C0', 'iceblue': '#99CCFF', 'navy': '#000080',
    'jet black': '#0A0A0A', 'cherry': '#DE3163', 'graphite': '#4A4A4A', 'olive': '#808000',
    'lime': '#BFFF00', 'coral': '#FF7F50'
};

function parseSpecs(specText) {
    if (!specText) return [];
    const lines = specText.split('\n').map(l => l.trim()).filter(Boolean);
    const result = [];
    for (let i = 1; i < lines.length - 1; i += 2) {
        const key = lines[i];
        const val = lines[i + 1];
        if (key && val && key.length < 50 && val.length < 100 && !key.includes('«') && !val.includes('char') && !key.includes('Основные')) {
            result.push({ [key]: val });
        }
    }
    return result.slice(0, 10);
}

function detectCategory(name) {
    const n = name.toLowerCase();
    if (n.includes('iphone') || n.includes('iphone')) return 'iPhone';
    if (n.includes('macbook') || (n.includes('mac ') && !n.includes('watch')) || n.includes('imac')) return 'Mac';
    if (n.includes('ipad') || n.includes('ipad')) return 'iPad';
    if ((n.includes('watch') && !n.includes('зарядк')) || n.includes('watch')) return 'Watch';
    if (n.includes('airpods') || n.includes('наушники') || n.includes('beats') || n.includes('sony wh-')) return 'Audio';
    if (n.includes('чехол') || n.includes('зарядк') || n.includes('pencil') || n.includes('magsafe') || n.includes('mouse') || n.includes('airtag') || n.includes('геймпад') || n.includes('dual')) return 'Accessory';
    if (n.includes('playstation') || n.includes('ps5') || n.includes('xbox') || n.includes('nintendo') || n.includes('ps portal')) return 'Gaming';
    if (n.includes('dyson') || n.includes('фен') || n.includes('стайлер') || n.includes('выпрямитель') || n.includes('пылесос') || n.includes('расчёск') || n.includes('очиститель')) return 'Home';
    if (n.includes('gopro') || n.includes('insta') || n.includes('canon') || n.includes('экшн')) return 'Photo';
    if (n.includes('яндекс') || n.includes('алиса') || n.includes('станция')) return 'Home';
    if (n.includes('samsung') || n.includes('galaxy') || n.includes('s25') || n.includes('s26') || n.includes('a3') || n.includes('a5') || n.includes('a1') || n.includes('z fold') || n.includes('flip')) return 'Samsung';
    if (n.includes('poco') || n.includes('xiaomi') || n.includes('redmi') || n.includes('note 14') || n.includes('note 15') || n.includes('mi 14t') || n.includes('mi 15')) return 'Xiaomi';
    if (n.includes('google') || n.includes('pixel')) return 'Google';
    if (n.includes('huawei')) return 'Huawei';
    if (n.includes('nothing')) return 'Other';
    if (n.includes('oneplus')) return 'Other';
    return 'Other';
}

function detectBrand(name) {
    const n = name.toLowerCase();
    if (n.includes('apple')) return 'Apple';
    if (n.includes('samsung') || n.includes('galaxy')) return 'Samsung';
    if (n.includes('xiaomi') || n.includes('poco') || n.includes('redmi')) return 'Xiaomi';
    if (n.includes('sony')) return 'Sony';
    if (n.includes('dyson')) return 'Dyson';
    if (n.includes('garmin') || n.includes('fenix') || n.includes('forerunner') || n.includes('vivoactive')) return 'Garmin';
    if (n.includes('huawei')) return 'Huawei';
    if (n.includes('google') || n.includes('pixel')) return 'Google';
    if (n.includes('marshall')) return 'Marshall';
    if (n.includes('gopro')) return 'GoPro';
    if (n.includes('nintendo')) return 'Nintendo';
    if (n.includes('playstation') || n.includes('ps5') || n.includes('ps portal')) return 'Sony';
    if (n.includes('nothing')) return 'Nothing';
    if (n.includes('oneplus')) return 'OnePlus';
    if (n.includes('canon')) return 'Canon';
    if (n.includes('labubu')) return 'Labubu';
    if (n.includes('insta360') || n.includes('insta')) return 'Insta360';
    if (n.includes('ray-ban') || n.includes('wayfarer')) return 'Ray-Ban';
    if (n.includes('яндекс') || n.includes('алиса')) return 'Yandex';
    return 'Apple';
}

function extractStorage(name) {
    const match = name.match(/(\d+)\s*(?:ГБ|TB|тб|ТБ|gb|tb)/i);
    if (match) {
        let val = parseInt(match[1]);
        if (match[0].toUpperCase().includes('TB') || match[0].includes('тб')) val *= 1000;
        return val;
    }
    return null;
}

function stripColor(name) {
    let base = name;
    for (const c of COLOR_NAMES) {
        const idx = base.toLowerCase().lastIndexOf(c);
        if (idx > name.length * 0.3) {
            base = base.substring(0, idx).trim().replace(/[\/,;:-]+$/, '').trim();
        }
    }
    // Also clean trailing color-like words
    return base;
}

// Read all raw products
const lines = fs.readFileSync(productsPath, 'utf8').split('\n').filter(Boolean);
const allProducts = new Map();
const idToRaw = new Map();

for (const line of lines) {
    try {
        const raw = JSON.parse(line);
        const id = parseInt(raw.product_id || raw.source?.product_id || 0);
        if (!id) continue;
        if (idToRaw.has(id)) continue;
        idToRaw.set(id, raw);
    } catch (e) {}
}

// Build color groups using property_32_ids relations
console.log(`Parsed ${idToRaw.size} raw products`);

const processed = new Set();
const groups = [];

for (const [id, raw] of idToRaw) {
    if (processed.has(id)) continue;

    // Collect color variant IDs from this product's relations
    const relColorIds = raw.relations?.property_32_ids || [];
    const relStorageIds = raw.relations?.property_30_ids || [];
    
    // Collect all IDs for this group: this product + its color variants
    const groupIds = new Set([id, ...relColorIds]);
    
    // Also check if any of the color variants have their own color relations
    let expanded = true;
    while (expanded) {
        expanded = false;
        for (const gid of [...groupIds]) {
            const gRaw = idToRaw.get(gid);
            if (!gRaw || processed.has(gid)) continue;
            const moreIds = gRaw.relations?.property_32_ids || [];
            for (const mid of moreIds) {
                if (!groupIds.has(mid)) { groupIds.add(mid); expanded = true; }
            }
        }
    }

    // Filter to valid IDs that exist and are not processed
    const validIds = [...groupIds].filter(gid => idToRaw.has(gid) && !processed.has(gid) && gid > 0);
    
    if (validIds.length === 0) continue;

    // Add ALL same-name storage variants to this group
    const baseRaw = idToRaw.get(validIds[0]);
    const baseName = baseRaw?.name || '';
    const baseStorage = extractStorage(baseName);
    
    // For iPhones/Macs, also find other storage variants of the same model+color
    // We'll handle this by grouping later
    
    for (const gid of validIds) processed.add(gid);
    groups.push(validIds);
}

// For products not in any color group, create singleton groups
for (const [id] of idToRaw) {
    if (!processed.has(id)) {
        groups.push([id]);
        processed.add(id);
    }
}

console.log(`Created ${groups.length} groups`);

// Now build the merged products
const mergedProducts = [];

for (const groupIds of groups) {
    const members = groupIds.map(id => idToRaw.get(id)).filter(Boolean);
    if (members.length === 0) continue;

    // Sort by ID for consistency
    members.sort((a, b) => parseInt(a.product_id) - parseInt(b.product_id));

    const firstName = members[0].name || '';
    const baseName = stripColor(firstName).trim() || firstName;
    
    // Extract common fields from the first member
    const cat = detectCategory(firstName);
    const brand = detectBrand(firstName);
    const storage = extractStorage(firstName);
    
    // Collect all colors
    const colors = [];
    let bestImage = FALLBACK_IMG;
    let bestDesc = '';
    let bestSpecs = [];
    let bestPrice = Infinity;
    let bestOldPrice = null;
    let bestBadge = null;
    let gallery = [];
    
    for (const member of members) {
        const name = member.name || '';
        const offers = member.pricing?.offers || [];
        
        // Get color
        const lower = name.toLowerCase();
        let colorName = 'Standard';
        let colorHex = '#CCCCCC';
        for (const cname of COLOR_NAMES) {
            if (lower.includes(cname)) {
                colorName = cname;
                colorHex = COLOR_MAP[cname] || '#CCCCCC';
                break;
            }
        }

        // Get price
        let price = member.pricing?.min_price || 99990;
        let oldPrice = null;
        for (const offer of offers) {
            const p = typeof offer.price === 'string' ? parseInt(offer.price.replace(/\D/g, '')) : offer.price;
            const op = typeof offer.old_price === 'string' ? parseInt(offer.old_price.replace(/\D/g, '')) : offer.old_price;
            if (p && p > 0 && p < price) {
                price = p;
                if (op && op > p) oldPrice = op;
            }
        }
        if (price < bestPrice) {
            bestPrice = price;
            bestOldPrice = oldPrice;
        }

        const photo = member.photos?.[0]?.normalized_url || member.photos?.[0]?.url || '';
        if (photo && bestImage === FALLBACK_IMG) bestImage = photo;

        const memberGallery = (member.photos || []).map(p => p.normalized_url || p.url).filter(Boolean);
        if (memberGallery.length > gallery.length) gallery = memberGallery;

        const desc = member.properties?.html?.['20']?.clean_text || '';
        if (desc && !bestDesc) bestDesc = desc;

        const specText = member.properties?.html?.['21']?.clean_text || '';
        const specs = parseSpecs(specText);
        if (specs.length > bestSpecs.length) bestSpecs = specs;

        // Check if this member's photo is different from others (it's a different color image)
        const memberImg = photo || FALLBACK_IMG;
        colors.push({
            n: colorName,
            c: colorHex,
            image: memberImg
        });
    }

    if (bestOldPrice && bestOldPrice > bestPrice) {
        bestBadge = `-${Math.round((1 - bestPrice / bestOldPrice) * 100)}%`;
    }

    mergedProducts.push({
        id: members[0].id,
        name: baseName,
        price: bestPrice,
        oldPrice: bestOldPrice,
        cat,
        badge: bestBadge,
        brand,
        storage,
        image: bestImage,
        desc: bestDesc ? bestDesc.substring(0, 300).replace(/\s+/g, ' ').trim() : '',
        colors,
        specs: bestSpecs.slice(0, 8),
        gallery: gallery.slice(1, 5)
    });
}

// Write products
const outputPath = path.join(__dirname, 'products.json');
fs.writeFileSync(outputPath, JSON.stringify(mergedProducts, null, 2), 'utf8');

// Also write JS version
const js = 'var PRODUCTS_DATA = ' + JSON.stringify(mergedProducts) + ';';
fs.writeFileSync(path.join(__dirname, 'products-data.js'), js, 'utf8');

console.log(`Generated ${mergedProducts.length} grouped products → products.json + products-data.js`);
