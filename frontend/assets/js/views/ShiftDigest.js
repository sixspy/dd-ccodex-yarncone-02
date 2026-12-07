(function () {
  window.ShiftDigest = {
    data() {
      return { board: null, cuts: [], err: "" };
    },
    methods: {
      async load() {
        try {
          const [b, p] = await Promise.all([YarnApi.shiftBoard(), YarnApi.pendingCuts()]);
          this.board = b;
          this.cuts = p.items || [];
        } catch (e) {
          this.err = e.message;
        }
      },
    },
    mounted() {
      this.load();
    },
    template:
      '<div class="panel">' +
      '<div class="panel-head">班次摘要与裁切口</div>' +
      '<p class="err" v-if="err" style="padding:0 16px">{{ err }}</p>' +
      '<div class="detail-grid" v-if="board">' +
      '<div><h3>在制概况</h3>' +
      '<div class="kv" v-for="(cnt, st) in board.digest.by_status" :key="st">' +
      '<span class="k">{{ st }}</span><span>{{ cnt }} 批</span></div>' +
      '<p>含水偏高 {{ board.digest.moist_high }} 批 · 色牢待回 {{ board.digest.colorfast_wait }} 批</p>' +
      '<h3>可出库灯（逐批硬闸）</h3>' +
      '<div class="table-wrap"><table class="data"><thead><tr><th>纱批</th><th>灯</th><th>阻塞</th></tr></thead><tbody>' +
      '<tr v-for="g in board.outbound_lights" :key="g.lot_id">' +
      '<td>{{ g.lot_code }} · {{ g.color_name }}</td>' +
      '<td><span :class="g.can_ship ? \'badge\' : \'badge badge-warn\'">{{ g.can_ship ? "可出库" : "禁出" }}</span></td>' +
      '<td>{{ (g.blockers || []).join("、") || "—" }}</td></tr>' +
      '</tbody></table></div></div>' +
      '<div><h3>盖章人 / 回样人对照（同框批号）</h3>' +
      '<div class="table-wrap"><table class="data"><thead><tr><th>纱批号</th><th>布条批号</th><th>回样人</th><th>盖章人</th><th>签号</th></tr></thead><tbody>' +
      '<tr v-for="row in board.colorfast_sign_pairs" :key="row.lot_code">' +
      '<td>{{ row.lot_code }}</td><td>{{ row.strip_lot_code }}</td>' +
      '<td>{{ row.returned_by }}</td><td>{{ row.signed_by || "未盖章" }}</td>' +
      '<td>{{ row.slip_code || "—" }}</td></tr>' +
      '</tbody></table></div>' +
      '<h3>待实现裁切（{{ cuts.length }}）</h3>' +
      '<ul style="font-size:0.85rem;max-height:260px;overflow:auto;padding-left:18px">' +
      '<li v-for="c in cuts" :key="c.id">{{ c.label }}</li></ul></div></div></div>',
  };
})();
