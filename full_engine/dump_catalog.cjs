const fs=require('node:fs');
const {catalog,rawPrintingMetadata}=require('./dist/catalog.cjs');
fs.mkdirSync('../outputs',{recursive:true});
fs.writeFileSync('../outputs/hij-native-catalog-20261225.json',JSON.stringify(catalog));
fs.writeFileSync('../outputs/hij-native-raw-metadata-20261225.json',JSON.stringify(rawPrintingMetadata));
const counts={};for(const card of catalog.cards)counts[card.mark||'basic_energy']=(counts[card.mark||'basic_energy']||0)+1;
console.log(JSON.stringify({cards:catalog.cards.length,marks:counts,duplicates:catalog.duplicates.length,needsAudit:catalog.cards.filter(c=>c.implementation.needsAudit).length}));
