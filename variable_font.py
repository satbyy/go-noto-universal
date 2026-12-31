#!/usr/bin/env python3

"""Build a Light / Regular / Bold variable font from three aligned static merges."""

import sys
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._f_v_a_r import Axis, NamedInstance
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.misc.roundTools import otRound
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools import subset


LIGHT_WEIGHT = 300
REGULAR_WEIGHT = 400
BOLD_WEIGHT = 700

LIGHT_NAME_ID = 400
REGULAR_NAME_ID = 401
BOLD_NAME_ID = 402
WEIGHT_NAME_ID = 403

LIGHT_AXES = {"wght": (-1.0, -1.0, 0)}
BOLD_AXES = {"wght": (0, 1.0, 1.0)}


def glyph_coordinates(font, name):
    glyf_tag = "GLYF" if "GLYF" in font else "glyf"
    hmtx_tag = "HMTX" if "HMTX" in font else "hmtx"
    coordinates, _ = font[glyf_tag]._getCoordinatesAndControls(
        name, font[hmtx_tag].metrics
    )
    return coordinates


def point_deltas(base, other):
    return [
        (otRound(b[0] - a[0]), otRound(b[1] - a[1]))
        for a, b in zip(base, other)
    ]


def has_deltas(deltas):
    return any(dx or dy for dx, dy in deltas)


def build_gvar(light, regular, bold, output):
    gvar_tag = "GVAR" if len(regular.getGlyphOrder()) > 0xFFFF else "gvar"
    gvar = newTable(gvar_tag)
    gvar.axisCount = 1
    gvar.variations = {}

    for name in regular.getGlyphOrder():
        base = glyph_coordinates(regular, name)
        light_coords = glyph_coordinates(light, name)
        bold_coords = glyph_coordinates(bold, name)
        if not (len(base) == len(light_coords) == len(bold_coords)):
            continue

        variations = []
        light_deltas = point_deltas(base, light_coords)
        bold_deltas = point_deltas(base, bold_coords)
        if has_deltas(light_deltas):
            variations.append(TupleVariation(LIGHT_AXES, light_deltas))
        if has_deltas(bold_deltas):
            variations.append(TupleVariation(BOLD_AXES, bold_deltas))
        if variations:
            gvar.variations[name] = variations

    output[gvar_tag] = gvar


def advance_width(font, name):
    hmtx_tag = "HMTX" if "HMTX" in font else "hmtx"
    return font[hmtx_tag][name][0]


def build_hvar(light, regular, bold, output):
    def region(start, peak, end):
        axis = otTables.VarRegionAxis()
        axis.StartCoord, axis.PeakCoord, axis.EndCoord = start, peak, end
        return axis

    glyph_order = regular.getGlyphOrder()
    # Store one delta pair per distinct advance-width change and point each
    # glyph at it via an AdvWidthMap, so glyph count is not limited to 65535.
    unique_deltas = {(0, 0): 0}
    width_map = {}
    for name in glyph_order:
        base = advance_width(regular, name)
        pair = (advance_width(light, name) - base, advance_width(bold, name) - base)
        if pair == (0, 0):
            continue
        if pair not in unique_deltas:
            unique_deltas[pair] = len(unique_deltas)
        width_map[name] = unique_deltas[pair]

    var_region_list = otTables.VarRegionList()
    var_region_list.Region = []
    for start, peak, end in [(-1.0, -1.0, 0.0), (0.0, 1.0, 1.0)]:
        r = otTables.VarRegion()
        r.VarRegionAxis = [region(start, peak, end)]
        var_region_list.Region.append(r)

    items = [list(pair) for pair in unique_deltas]
    var_data = otTables.VarData()
    var_data.Item = items
    var_data.ItemCount = len(items)
    var_data.VarRegionIndex = [0, 1]
    var_data.NumShorts = 0x8000 | 2  # int16 deltas (longWords flag set)
    var_data.VarRegionCount = 2

    var_store = otTables.VarStore()
    var_store.Format = 1
    var_store.VarRegionList = var_region_list
    var_store.VarData = [var_data]
    var_store.VarDataCount = 1

    adv_width_map = otTables.VarIdxMap()
    adv_width_map.mapping = {
        name: width_map.get(name, 0) for name in glyph_order
    }

    hvar = newTable("HVAR")
    hvar.table = otTables.HVAR()
    hvar.table.Version = 0x00010000
    hvar.table.VarStore = var_store
    hvar.table.AdvWidthMap = adv_width_map
    output["HVAR"] = hvar


def add_names(font):
    names = font["name"]
    names.setName("Light", LIGHT_NAME_ID, 3, 1, 0x409)
    names.setName("Regular", REGULAR_NAME_ID, 3, 1, 0x409)
    names.setName("Bold", BOLD_NAME_ID, 3, 1, 0x409)
    names.setName("Weight", WEIGHT_NAME_ID, 3, 1, 0x409)


def build_fvar_and_avar(font):
    fvar = newTable("fvar")
    axis = Axis()
    axis.axisTag = "wght"
    axis.minValue = LIGHT_WEIGHT
    axis.defaultValue = REGULAR_WEIGHT
    axis.maxValue = BOLD_WEIGHT
    axis.axisNameID = WEIGHT_NAME_ID
    fvar.axes = [axis]

    fvar.instances = []
    for weight, name_id in [(LIGHT_WEIGHT, LIGHT_NAME_ID),
                            (REGULAR_WEIGHT, REGULAR_NAME_ID),
                            (BOLD_WEIGHT, BOLD_NAME_ID)]:
        instance = NamedInstance()
        instance.coordinates = {"wght": weight}
        instance.subfamilyNameID = name_id
        instance.postscriptNameID = 0xFFFF
        instance.flags = 0
        fvar.instances.append(instance)
    font["fvar"] = fvar

    # Snap CSS weights to the three designed weights while keeping the required
    # avar endpoints (-1->-1, 0->0, 1->1) and non-decreasing output values:
    # 300-349 -> Light (-1), 350-549 -> Regular (0), 550-700 -> Bold (+1).
    avar = newTable("avar")
    avar.segments = {
        "wght": {
            -1.0: -1.0,
            -0.502: -1.0,
            -0.5001: 0.0,
            0.0: 0.0,
            0.499: 0.0,
            0.4999: 1.0,
            1.0: 1.0,
        }
    }
    font["avar"] = avar


def build_stat(font):
    stat = newTable("STAT")
    table = otTables.STAT()
    table.Version = 0x00010001
    axis_record = otTables.AxisRecord()
    axis_record.AxisTag = "wght"
    axis_record.AxisNameID = WEIGHT_NAME_ID
    axis_record.AxisOrdering = 0
    array = otTables.AxisRecordArray()
    array.Axis = [axis_record]
    table.DesignAxisRecord = array
    table.DesignAxisCount = 1

    values = []
    for weight, name_id in [(LIGHT_WEIGHT, LIGHT_NAME_ID),
                            (REGULAR_WEIGHT, REGULAR_NAME_ID),
                            (BOLD_WEIGHT, BOLD_NAME_ID)]:
        v = otTables.AxisValue()
        v.Format = 1
        v.AxisIndex = 0
        v.Flags = 0
        v.Value = weight
        v.ValueNameID = name_id
        values.append(v)
    table.AxisValueArray = otTables.AxisValueArray()
    table.AxisValueArray.AxisValue = values
    table.AxisValueCount = len(values)
    table.ElidedFallbackNameID = 2
    stat.table = table
    font["STAT"] = stat


def main():
    mode = sys.argv[1]
    if mode == "instance":
        source_path, weight, output_path = sys.argv[2:5]
        font = TTFont(source_path)
        location = {a.axisTag: (a.defaultValue if a.axisTag != "wght" else int(weight))
                    for a in font["fvar"].axes}
        instance = instantiateVariableFont(font, location, inplace=False)
        instance.save(output_path)
    elif mode == "subset-cjk":
        source_path, reference_path, output_path = sys.argv[2:5]
        reference = TTFont(reference_path, lazy=True)
        unicodes = set(reference.getBestCmap())
        reference.close()
        font = TTFont(source_path)
        options = subset.Options()
        options.glyph_names = True
        options.layout_features = ["*"]
        options.drop_tables += ["vhea", "vmtx"]
        options.recommended_glyphs = True
        options.passthrough_tables = True
        sub = subset.Subsetter(options=options)
        sub.populate(unicodes=unicodes)
        sub.subset(font)
        font.save(output_path)
    elif mode == "build":
        light_path, regular_path, bold_path, output_path = sys.argv[2:6]
        light = TTFont(light_path)
        regular = TTFont(regular_path)
        bold = TTFont(bold_path)

        order = regular.getGlyphOrder()
        if light.getGlyphOrder() != order or bold.getGlyphOrder() != order:
            raise SystemExit("ERROR: glyph orders differ between Light, Regular and Bold")

        output = TTFont(regular_path)
        build_gvar(light, regular, bold, output)
        build_hvar(light, regular, bold, output)
        add_names(output)
        build_fvar_and_avar(output)
        build_stat(output)
        output["OS/2"].usWeightClass = REGULAR_WEIGHT
        output.save(output_path)
        print("Variable glyphs:",
              len(output["GVAR" if "GVAR" in output else "gvar"].variations))
    else:
        raise SystemExit("Usage: variable_font.py {instance|subset-cjk|build} ...")


if __name__ == "__main__":
    main()
