/* Render every section. Each one states its finding in the card title, so the
   page reads as an argument rather than a wall of charts. */
function drawAll(){
  const v = I.vendor_concentration, s = I.spend, p = I.price_position,
        mm = I.maintenance_mix, u = I.utilisation, ic = I.idle_capacity,
        m = I.matching, ca = I.cost_per_asset, rr = I.repeat_repairs,
        dt = I.downtime, tr = I.tracker_reliability, op = I.opportunity,
        sc = I.scope;

  document.getElementById('subtitle').textContent =
    `Twelve months of a ${sc.assets}-asset mixed fleet — ${sc.tractors} tractors, `+
    `${sc.trailers} trailers — rebuilt from four source systems into one `+
    `warehouse, then asked what it was costing.`;

  document.getElementById('scope').innerHTML =
    `<b>Read the cost figures this way.</b> They are shop maintenance and repair `+
    `invoices only: ${num(s.invoices)} invoices, ${num(s.line_items)} line items, `+
    `${money(s.total)} over ${sc.period_start} to ${sc.period_end}. Fuel, tolls, `+
    `driver pay, insurance, tractor lease and warranty-covered work never enter `+
    `this workflow and are not in the data. Margin figures rest on stated `+
    `assumptions and are an order of magnitude, not a measured loss. `+
    `The dataset is synthetic, generated to mirror a real operation's structure `+
    `and failure modes.`;

  /* ---------- KPI row ---------- */
  document.getElementById('kpis').innerHTML = [
    [money(s.total), 'Maintenance spend', `${num(s.invoices)} invoices across ${v.vendors} vendors`],
    [pct(v.top_shop_pct,0), 'Concentrated in one shop', `top three vendors take ${pct(v.top3_pct,0)}`],
    [pct(mm.unplanned_pct,0), 'Of spend is unplanned', `reactive work, not scheduled`],
    [money(op.recoverable_total), 'Directly recoverable', `${pct(op.recoverable_pct_of_spend)} of spend, three findings`],
  ].map(([val,lab,note])=>
    `<div class="kpi"><div class="v">${val}</div><div class="l">${lab}</div>`+
    `<div class="n">${note}</div></div>`).join('');

  /* ---------- vendors ---------- */
  let c = card('c-vendor',
    `One shop takes ${pct(v.top_shop_pct,0)} of maintenance spend`,
    `${money(s.total)} across ${v.vendors} vendors. The top three take `+
    `${pct(v.top3_pct,0)} between them — there is no price benchmark and no `+
    `fallback if the primary shop loses capacity.`);
  const vend=[...D.vendors].sort((a,b)=>b.total_spend-a.total_spend);
  hbar(c.plot, vend, {
    v:r=>r.total_spend, label:r=>r.shop_name,
    colour:r=>r.shop_kind==='primary'?css('--s1'):css('--deemph'),
    valueLabel:r=>pct(r.pct_of_spend), axisFmt:kmoney, padL:188, rowH:25,
    tip:r=>`<b>${r.shop_name}</b>${r.location} · ${r.shop_kind}<br>`+
      `${money(r.total_spend)} over ${num(r.invoices)} invoices<br>`+
      `average ${money(r.avg_invoice)} · ${pct(r.pct_of_spend)} of spend`});
  c.tv.append(table(vend,[
    {h:'Shop',f:r=>r.shop_name},{h:'Location',f:r=>r.location},
    {h:'Type',f:r=>r.shop_kind},
    {h:'Invoices',n:1,f:r=>num(r.invoices)},
    {h:'Spend',n:1,f:r=>money(r.total_spend)},
    {h:'Avg',n:1,f:r=>money(r.avg_invoice)},
    {h:'Share',n:1,f:r=>pct(r.pct_of_spend)},
    {h:'Cumulative',n:1,f:r=>pct(r.cumulative_pct)}]));

  /* ---------- like for like ---------- */
  c = card('c-lfl',
    `Like for like, the primary shop is the dearest option`,
    `Its overall average invoice is the lowest of any vendor — but that is a mix `+
    `effect, because it does most of the small routine work. Within the same `+
    `work category it is dearer every time: about `+
    `${money(p.annual_overspend_estimate)} a year, `+
    `${pct(p.overspend_pct_of_total_spend)} of total spend, at parity pricing.`);
  const lfl=[...D.price_like_for_like].sort((a,b)=>b.pct_vs_other-a.pct_vs_other);
  dumbbell(c.plot, lfl, {
    a:r=>r.avg_other, b:r=>r.avg_primary, label:r=>r.category,
    valueLabel:r=>'+'+pct(r.pct_vs_other,0), nameA:'Other shops', nameB:'Primary shop',
    tip:r=>`<b>${r.category}</b>primary ${money(r.avg_primary)} `+
      `(${num(r.n_primary)} invoices)<br>others ${money(r.avg_other)} `+
      `(${num(r.n_other)} invoices)<br>difference ${money(r.diff)} `+
      `· +${pct(r.pct_vs_other)}`});
  c.tv.append(table(lfl,[
    {h:'Category',f:r=>r.category},
    {h:'At primary',n:1,f:r=>num(r.n_primary)},
    {h:'Elsewhere',n:1,f:r=>num(r.n_other)},
    {h:'Avg primary',n:1,f:r=>money(r.avg_primary)},
    {h:'Avg other',n:1,f:r=>money(r.avg_other)},
    {h:'Difference',n:1,f:r=>money(r.diff)},
    {h:'vs other',n:1,f:r=>'+'+pct(r.pct_vs_other)}]));

  /* ---------- planned vs unplanned ---------- */
  c = card('c-monthly',
    `${pct(mm.unplanned_pct,0)} of maintenance spend is unplanned`,
    `Planned ${money(mm.planned_spend)} against unplanned `+
    `${money(mm.unplanned_spend)}, of which ${money(mm.roadside_spend)} `+
    `(${pct(mm.roadside_pct)}) was bought at roadside rates. PM adherence itself `+
    `is sound — ${pct(mm.pm_compliance_pct)} of measured intervals on target — so `+
    `the reactive share is a mix problem, not a discipline problem.`);
  stacked(c.plot, D.monthly_spend, {
    a:r=>r.planned, b:r=>r.unplanned, label:r=>r.year_month.slice(2),
    nameA:'Planned — PM and inspection',
    nameB:'Unplanned — repair, tyres, roadside',
    tip:r=>`<b>${r.year_month}</b>planned ${money(r.planned)}<br>`+
      `unplanned ${money(r.unplanned)}<br>roadside ${money(r.roadside)}<br>`+
      `total ${money(r.total)} · ${pct(r.unplanned_pct)} unplanned`});
  c.tv.append(table(D.monthly_spend,[
    {h:'Month',f:r=>r.year_month},
    {h:'Invoices',n:1,f:r=>num(r.invoices)},
    {h:'Planned',n:1,f:r=>money(r.planned)},
    {h:'Unplanned',n:1,f:r=>money(r.unplanned)},
    {h:'Roadside',n:1,f:r=>money(r.roadside)},
    {h:'Total',n:1,f:r=>money(r.total)},
    {h:'Unplanned %',n:1,f:r=>pct(r.unplanned_pct)}]));

  /* ---------- utilisation ---------- */
  c = card('c-util',
    `The fleet ran ${pct(u.otr_pct)} of available tractor-days`,
    `${num(u.tractor_days)} tractor-days and ${num(u.miles)} miles over the year. `+
    `${pct(u.downtime_pct)} of days were spent in a shop — `+
    `${num(dt.shop_days)} tractor-days, about ${money(dt.margin_forgone)} of `+
    `margin at the fleet's own contribution per mile.`);
  line(c.plot, D.utilisation, {
    v:r=>r.utilisation_pct, label:r=>r.year_month.slice(2),
    axisFmt:x=>pct(x,0),
    tip:r=>`<b>${r.year_month}</b>${pct(r.utilisation_pct)} running<br>`+
      `${num(r.otr)} OTR · ${num(r.yard)} yard · ${num(r.maintenance)} shop `+
      `· ${num(r.off_duty)} off<br>${num(r.miles_run)} miles`});
  c.tv.append(table(D.utilisation,[
    {h:'Month',f:r=>r.year_month},
    {h:'Tractor-days',n:1,f:r=>num(r.tractor_days)},
    {h:'OTR',n:1,f:r=>num(r.otr)},{h:'Yard',n:1,f:r=>num(r.yard)},
    {h:'Shop',n:1,f:r=>num(r.maintenance)},{h:'Off',n:1,f:r=>num(r.off_duty)},
    {h:'Utilisation',n:1,f:r=>pct(r.utilisation_pct)},
    {h:'Miles',n:1,f:r=>num(r.miles_run)}]));

  /* ---------- idle trailers ---------- */
  c = card('c-idle',
    `Trailers idle ${pct(ic.trailer_idle_pct,0)} of the year`,
    `${num(ic.trailer_idle_days)} idle trailer-days — about `+
    `${money(ic.trailer_holding_cost_idle)} of holding cost on capacity that `+
    `earned nothing. Unit ${ic.worst_trailer} sat still `+
    `${pct(ic.worst_trailer_idle_pct,0)} of its days. Share is of days with a `+
    `known status: ${ic.trailers_unmeasurable} trailer has no working tracker, `+
    `so its idle share is unknown rather than zero, and it is left out.`);
  const idle=D.trailer_idle.filter(r=>r.idle_pct!==null)
                           .sort((a,b)=>b.idle_pct-a.idle_pct);
  hbar(c.plot, idle, {
    v:r=>r.idle_pct, label:r=>r.trailer_unit, valueLabel:r=>pct(r.idle_pct,0),
    axisFmt:x=>pct(x,0), padL:66, padR:52, rowH:21,
    ref:ic.trailer_idle_pct, refLabel:'fleet average',
    tip:r=>`<b>Trailer ${r.trailer_unit}</b>${r.authority} · tracker ${r.tracker} `+
      `· ${r.age_years}yr<br>${num(r.idle_days)} idle of ${num(r.days)} days `+
      `(${pct(r.idle_pct)})<br>holding cost ${money(r.idle_holding_cost)}`});
  c.tv.append(table(D.trailer_idle,[
    {h:'Trailer',f:r=>r.trailer_unit},{h:'Tracker',f:r=>r.tracker},
    {h:'Days',n:1,f:r=>num(r.days)},
    {h:'Measured',n:1,f:r=>num(r.measured_days)},
    {h:'OTR',n:1,f:r=>num(r.otr_days)},
    {h:'Idle',n:1,f:r=>num(r.idle_days)},
    {h:'Idle %',n:1,f:r=>r.idle_pct===null?'not measurable':pct(r.idle_pct)},
    {h:'Holding',n:1,f:r=>money(r.idle_holding_cost)}]));

  /* ---------- empty tractors ---------- */
  c = card('c-empty',
    `${num(ic.empty_otr_days)} running days with nothing behind`,
    `${pct(ic.empty_otr_pct)} of running tractor-days had no company trailer `+
    `attached — about ${money(ic.empty_margin_forgone)} of margin exposed. `+
    `Power-only tractors are excluded: they are meant to run that way.`);
  const emp=[...D.empty_tractors].sort((a,b)=>b.otr_days_empty-a.otr_days_empty);
  hbar(c.plot, emp, {
    v:r=>r.otr_days_empty, label:r=>r.truck_unit,
    valueLabel:r=>num(r.otr_days_empty), axisFmt:x=>num(Math.round(x)),
    padL:66, padR:52, rowH:21,
    tip:r=>`<b>Tractor ${r.truck_unit}</b>${r.authority} · ${r.age_years}yr<br>`+
      `${num(r.otr_days_empty)} empty of ${num(r.otr_days)} running days `+
      `(${pct(r.empty_pct)})<br>margin exposed ${money(r.margin_exposed)}`});
  c.tv.append(table(emp,[
    {h:'Tractor',f:r=>r.truck_unit},{h:'Authority',f:r=>r.authority},
    {h:'OTR days',n:1,f:r=>num(r.otr_days)},
    {h:'Empty',n:1,f:r=>num(r.otr_days_empty)},
    {h:'Empty %',n:1,f:r=>pct(r.empty_pct)},
    {h:'Margin',n:1,f:r=>money(r.margin_exposed)}]));

  /* ---------- cost per mile ---------- */
  c = card('c-cpm',
    `Maintenance cost per mile varies ${ca.spread_multiple}× across the tractors`,
    `Fleet average ${money3(ca.fleet_cost_per_mile)} per tractor-mile over `+
    `${num(ca.total_miles)} miles. Five units — `+
    `${ca.top5_units.join(', ')} — carry ${pct(ca.top5_share_pct,0)} of tractor `+
    `maintenance spend between them.`);
  const cpm=[...D.cost_per_mile].sort((a,b)=>b.cost_per_mile-a.cost_per_mile);
  const top5=new Set(ca.top5_units);
  hbar(c.plot, cpm, {
    v:r=>r.cost_per_mile, label:r=>r.truck_unit,
    colour:r=>top5.has(String(r.truck_unit))?css('--s1'):css('--deemph'),
    valueLabel:r=>money3(r.cost_per_mile), axisFmt:x=>'$'+x.toFixed(2),
    padL:66, padR:72, rowH:21,
    ref:ca.fleet_cost_per_mile, refLabel:'fleet average',
    tip:r=>`<b>Tractor ${r.truck_unit}</b>${r.authority} · ${r.age_years}yr<br>`+
      `${money(r.total_spend)} over ${num(r.miles_run)} miles<br>`+
      `${money3(r.cost_per_mile)} per mile`});
  c.tv.append(table(cpm,[
    {h:'Tractor',f:r=>r.truck_unit},{h:'Authority',f:r=>r.authority},
    {h:'Age',n:1,f:r=>r.age_years},
    {h:'Miles',n:1,f:r=>num(r.miles_run)},
    {h:'Spend',n:1,f:r=>money(r.total_spend)},
    {h:'$ / mile',n:1,f:r=>money3(r.cost_per_mile)}]));

  /* ---------- matcher ---------- */
  c = card('c-match',
    `Inferring the pairings beat the roster sheet ${m.improvement_multiple}×`,
    `Nothing in the source systems says which trailer a tractor is pulling. `+
    `The roster sheet claims to and is right ${pct(m.roster_accuracy)} of the `+
    `time; matching tractors to trailers on position is right `+
    `${pct(m.engine_accuracy)}, scored against held-back ground truth. `+
    `${pct(m.high_confidence_accuracy)} on the pairings it calls high `+
    `confidence, and it asks a human about ${pct(m.needs_confirmation_pct)} `+
    `rather than guessing.`);
  const acc=[
    {k:'Roster sheet alone', v:m.roster_accuracy, e:false},
    {k:'Matcher — all pairings', v:m.engine_accuracy, e:true},
    {k:'Matcher — auto-accepted', v:m.auto_accepted_accuracy, e:true},
    {k:'Matcher — high confidence', v:m.high_confidence_accuracy, e:true}];
  hbar(c.plot, acc, {
    v:r=>r.v, label:r=>r.k, valueLabel:r=>pct(r.v),
    colour:r=>r.e?css('--s1'):css('--deemph'),
    axisFmt:x=>pct(x,0), axisMax:100, padL:188, padR:74, rowH:28,
    tip:r=>`<b>${r.k}</b>${pct(r.v)} of ${num(m.pairings)} tractor-days correct`});
  c.tv.append(table(D.matcher_accuracy,[
    {h:'Method',f:r=>r.method},{h:'Scope',f:r=>r.scope},
    {h:'Days',n:1,f:r=>num(r.n)},{h:'Correct',n:1,f:r=>num(r.correct)},
    {h:'Accuracy',n:1,f:r=>pct(r.accuracy*100)}]));

  /* ---------- validation ---------- */
  c = card('c-checks',
    `${I.pipeline.validation_checks} checks, all passing`,
    `Each one is a statement that can fail, run against the cleaned data. `+
    `On the raw feeds, five of them failed.`);
  c.plot.append(table(D.validation,[
    {h:'',f:r=>`<span class="pill ${r.failed>0?'no':'ok'}">${r.check}</span>`},
    {h:'Check',f:r=>r.description},
    {h:'Rows',n:1,f:r=>num(r.checked)},
    {h:'Failed',n:1,f:r=>num(r.failed)}]));
  c.tv.append(table(D.validation,[
    {h:'ID',f:r=>r.check},{h:'Entity',f:r=>r.entity},
    {h:'Severity',f:r=>r.severity},{h:'Check',f:r=>r.description},
    {h:'Rows',n:1,f:r=>num(r.checked)},{h:'Failed',n:1,f:r=>num(r.failed)}]));

  /* ---------- cleaning ---------- */
  c = card('c-rules',
    `${num(I.pipeline.rows_corrected)} rows corrected on the way in`,
    `Seven rules, each recording what it changed on the row it changed, so any `+
    `figure traces back to the rule that touched it.`);
  const rules=[...D.cleaning_rules].filter(r=>r.affected>0)
    .sort((a,b)=>b.affected-a.affected);
  c.plot.append(table(rules,[
    {h:'Rule',f:r=>`<span class="pill">${r.rule}</span>`},
    {h:'What it did',f:r=>r.description},
    {h:'Rows',n:1,f:r=>num(r.affected)}]));
  c.tv.append(table(D.cleaning_rules,[
    {h:'Rule',f:r=>r.rule},{h:'Description',f:r=>r.description},
    {h:'Rows',n:1,f:r=>num(r.affected)}]));

  /* ---------- footer ---------- */
  document.getElementById('footer').innerHTML =
    `<p><b>Findings, split by what they actually are.</b> Directly recoverable: `+
    `${money(op.recoverable.shop_price_renegotiation)} on like-for-like shop `+
    `pricing, ${money(op.recoverable.warranty_recovery)} of comeback repairs `+
    `inside warranty (${num(rr.cases)} cases, ${num(rr.same_shop)} at the shop `+
    `that did the original work), and ${money(op.recoverable.duplicate_invoices)} `+
    `of duplicate invoices the pipeline removed — ${money(op.recoverable_total)} `+
    `in all. Separately, between ${money(op.margin_exposure_range[0])} and `+
    `${money(op.margin_exposure_range[1])} of margin is exposed through downtime, `+
    `empty running and idle trailers; those three overlap, so they are a range `+
    `rather than a total.</p>`+
    `<p><b>Data quality.</b> ${pct(tr.blind_pct)} of trailer-days had no usable `+
    `position: ${num(tr.absent_days)} absent from both tracker feeds and `+
    `${num(tr.stale_days)} stale by more than three days. One trailer has no `+
    `working tracker at all and is invisible every day of the year.</p>`+
    `<p>Built with Python, SQL, Excel and Power BI. Full method, source code and `+
    `the synthetic data generator: `+
    `<a href="https://github.com/__REPO__">github.com/__REPO__</a>.</p>`;
}
drawAll();
