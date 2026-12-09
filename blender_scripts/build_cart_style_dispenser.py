"""Fit the ADS trolley pump and instrument panel to the stationary dispenser.
Run with the dispenser blend open. Takes the installed ADS cart I3D directory
and the FS25 Blender importer's Python module directory (or zip subdirectory).
"""
from pathlib import Path
import math
import sys
import xml.etree.ElementTree as ET
import bpy
import bmesh
from mathutils import Matrix, Vector, Euler
from mathutils.geometry import interpolate_bezier

sys.path.insert(0,str(Path(bpy.data.filepath).resolve().parents[1]/"blender_scripts"))
import build_fluid_change_station_dispenser as guide
import build_fluid_change_station_sump as steelwork
import fs25_texture_prep as textures


def build(cart_dir, importer_dir):
    sys.path.insert(0,str(importer_dir))
    from i3d_shapes_reader import read_shapes_file
    from i3d_shapes_models import parse_shape_entity
    from i3d_shapes_to_meshdata import shape_to_mesh_data
    cart_dir=Path(cart_dir)
    xml=ET.parse(cart_dir/"oilDispenser.i3d")
    sf=read_shapes_file(str(cart_dir/xml.find("Shapes").get("externalShapesFile")))
    shapes={s.id:s for e in sf.entities if e.type==1 for s in [parse_shape_entity(e,sf.header.version)]}
    objs=bpy.data.objects
    visuals=objs["visuals"]
    pump=objs["pumpBox"]
    # Cart operator faces the opposite direction. Convert Y-up and rotate the
    # assembly as a unit so the controls face the station walkway.
    basis=Matrix(((-1,0,0,0),(0,0,1,0),(0,1,0,0),(0,0,0,1)))
    fit=Matrix.Translation((0,0.594,0.630)) @ basis
    axis=Matrix.Rotation(math.pi/2,4,"X")
    def source_pose(node):
        vec=lambda k,d:Vector(tuple(map(float,node.get(k,d).split())))
        return Matrix.LocRotScale(vec("translation","0 0 0"),Euler(tuple(math.radians(a) for a in vec("rotation","0 0 0"))),vec("scale","1 1 1"))
    def remove(name):
        old=objs.get(name)
        if old is not None:
            mesh=old.data
            bpy.data.objects.remove(old,do_unlink=True)
            if mesh and not mesh.users:bpy.data.meshes.remove(mesh)
    def finish(name,bm,mat,parent=visuals):
        remove(name)
        o=guide.mesh_object(name,bm,parent,bpy.data.materials[mat],35)
        guide.uv_unwrap([o])
        textures.add_uv1(o,shape_method="AABB")
        return o
    for n in ("holster","holsterBracket","pumpHousing","pumpFittings","displayScreen","displayDivider","cartPumpAssembly"):
        remove(n)
    bm=bmesh.new()
    # Continuous folded tube uprights, with a radiused crown and bolted feet.
    steelwork.add_pipe_run(bm,[(-.457,.376,.035),(-.457,.376,1.864),(.457,.376,1.864),(.457,.376,.035)],
                           .026,bend=.065,segs=12,arc_steps=5,fittings=False)
    for x in (-.457,.457):
        guide.add_box(bm,(.068,.82,.040),(x,.005,.020))
    for z in (.45,.835,1.065):
        guide.add_box(bm,(.907,.033,.039),(0,.379,z))
    guide.add_box(bm,(.885,.021,.410),(0,.387,1.619))
    guide.add_box(bm,(.355,.030,.394),(0,.384,1.22))
    guide.add_box(bm,(.896,.035,.030),(0,.379,1.395))
    finish("frame",bm,"disp_frame_mat")
    # Keep the barrel seat elevation and give the tray clearance on both sides.
    for name, width in (("dripTray",.800),("trayGrate",.916*.800/.960)):
        tray=objs[name]
        depth=.770 if name=="dripTray" else .810*.770/.860
        sx,sy=width/tray.dimensions.x,depth/tray.dimensions.y
        for vertex in tray.data.vertices:
            vertex.co.x*=sx
            vertex.co.y*=sy

    plate=objs["dispenserNameplate"]
    size=plate.dimensions
    width,height=size.x*1.35,size.z*1.35
    for key,*_ in guide.FLUIDS:
        ob=objs["sign_"+key]
        verts=ob.data.vertices
        old_w=max(v.co.x for v in verts)-min(v.co.x for v in verts)
        old_h=max(v.co.z for v in verts)-min(v.co.z for v in verts)
        for v in verts:
            v.co.x*=width/old_w
            v.co.z=1.712+(v.co.z-1.70)*height/old_h
        # Center about the actual face, including on subsequent rebuilds.
        dz=1.712-(max(v.co.z for v in verts)+min(v.co.z for v in verts))/2
        for v in verts:v.co.z+=dz
        label=objs["signText_"+key]
        label.location.z=1.712
        label.scale=(.9,.9,.9)
    bm=bmesh.new()
    for x in (-width/2+.016,width/2-.016):
        for z in (1.712-height/2+.016,1.712+height/2-.016):
            guide.add_cyl(bm,.005,.003,6,Matrix.Translation((x,.3675,z)) @ axis)
    finish("headerFasteners",bm,"disp_steel_mat")

    # The cart body is baked. Keep connected components wholly inside its pump
    # envelope, including the meter bezel, switches, face markings and motor.
    node=xml.find(".//Shape[@name='body']")
    md=shape_to_mesh_data(shapes[int(node.get("shapeId"))])
    roots=list(range(len(md.vertices)))
    def root(i):
        while i!=roots[i]:
            roots[i]=roots[roots[i]]
            i=roots[i]
        return i
    coincident={}
    for i,p in enumerate(md.vertices):
        key=tuple(round(a,5) for a in p)
        roots[i]=coincident.setdefault(key,i)
    for f in md.faces:
        a,b,c=(v[0] for v in f)
        roots[root(a)]=root(c)
        roots[root(b)]=root(c)
    groups={}
    for i,f in enumerate(md.faces):
        groups.setdefault(root(f[0][0]),[]).append(i)
    faces=[]
    for group in groups.values():
        pts=[md.vertices[v[0]] for i in group for v in md.faces[i]]
        if all(abs(x)<.175 and .377<y<.791 and -.325<z<-.220 for x,y,z in pts):
            faces.extend(group)
    indices=sorted({v[0] for i in faces for v in md.faces[i]})
    lookup={v:i for i,v in enumerate(indices)}
    mesh=bpy.data.meshes.new("cartPumpAssembly")
    mesh.from_pydata([fit@Vector(md.vertices[i]) for i in indices],[],[[lookup[v[0]] for v in md.faces[i]] for i in faces])
    material_ids=node.get("materialIds").split(",")
    for mid in material_ids:
        source=xml.find("Materials/Material[@materialId='%s']"%mid)
        matname="cart_"+source.get("name").split("|")[-1].strip()
        cp=source.find("CustomParameter[@name='colorScale']")
        color=tuple(map(float,(cp.get("value") if cp is not None else source.get("diffuseColor","0.1 0.1 0.1")).split()))[:3]
        metal=any(s in matname.lower() for s in ("alloy","steel"))
        mat=guide.material(matname,color,0.65 if metal else 0.05,0.45)
        mat["customShader"]="$data/shaders/vehicleShader.xml"
        mat["customParameterTemplate_brandColor_material"]="metalPainted" if metal else "plasticPainted"
        mat["customParameter_colorScale"]=" ".join(str(c) for c in color)
        mesh.materials.append(mat)
    mesh.polygons.foreach_set("material_index",[md.face_subsets[i] for i in faces])
    mesh.polygons.foreach_set("use_smooth",[True]*len(faces))
    mesh.normals_split_custom_set_from_vertices([basis.to_3x3()@Vector(md.normals[i]) for i in indices])
    ob=objs.new("cartPumpAssembly",mesh)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent=visuals
    bpy.context.view_layer.objects.active=ob
    mod=ob.modifiers.new("Remove planar subdivisions","DECIMATE")
    mod.decimate_type="DISSOLVE";mod.angle_limit=math.radians(1);mod.delimit={"MATERIAL","SHARP"}
    bpy.ops.object.modifier_apply(modifier=mod.name)
    mod=ob.modifiers.new("Simplify casting","DECIMATE");mod.ratio=.20
    bpy.ops.object.modifier_apply(modifier=mod.name)
    guide.uv_unwrap([ob]);textures.add_uv1(ob,shape_method="AABB")

    # Cart and station use the same ADS meter API. Bake the original glyphs
    # onto their matching nodes at the cart face's exact coordinates.
    display=xml.find(".//TransformGroup[@name='pumpDisplay']")
    def meter(element,mtx):
        mtx=mtx @ source_pose(element)
        if element.tag=="Shape":
            obj=objs[element.get("name")]
            mdigit=shape_to_mesh_data(shapes[int(element.get("shapeId"))])
            bm=bmesh.new()
            transform=obj.matrix_world.inverted() @ fit @ mtx
            vs=[bm.verts.new(transform@Vector(p)) for p in mdigit.vertices]
            for f in mdigit.faces:bm.faces.new([vs[v[0]] for v in f])
            old=obj.data;new=bpy.data.meshes.new(obj.name)
            bm.to_mesh(new);bm.free();obj.data=new
            new.materials.append(old.materials[0])
            if not old.users:bpy.data.meshes.remove(old)
            guide.uv_unwrap([obj])
        for child in element:meter(child,mtx)
    meter(display,Matrix.Identity(4))
    hose=objs["hoseStart"]
    hose.matrix_world=fit @ source_pose(xml.find(".//*[@name='hoseStart']")) @ axis.inverted()
    gun=objs["gunNode"]
    rot=fit @ source_pose(xml.find(".//*[@name='gunNode']")) @ axis.inverted()
    rot.translation=Vector((-.425,.223,1.248))
    gun.matrix_world=rot
    # Two small studs carry the hanging grip from the left upright.
    bm=bmesh.new()
    guide.add_box(bm,(.077,.022,.115),(-.446,.352,1.378))
    for x in (-.451,-.405):
        guide.add_cyl(bm,.007,.11,10,Matrix.Translation((x,.291,1.378))@axis)
    finish("gunHanger",bm,"cart_powder coated steel")
    # Connect the drum lance to the cart pump inlet (opposite the gun hose).
    barrel=objs["barrel"]
    dest=barrel.matrix_world.inverted() @ fit @ Vector((-.109,.432,-.275))
    bm=bmesh.new()
    start=Vector((.17,0,.924))
    path=interpolate_bezier(start,start+Vector((0,0,.17)),dest+Vector((.17,0,0)),dest,22)
    # Parallel-transport the section along the hose to avoid twisting at the crest.
    previous=None
    for i,point in enumerate(path):
        tangent=(path[min(i+1,len(path)-1)]-path[max(0,i-1)]).normalized()
        normal=tangent.orthogonal().normalized() if previous is None else old_tangent.rotation_difference(tangent)@normal
        side=tangent.cross(normal)
        ring=[bm.verts.new(point+.013*(math.cos(a*math.tau/12)*normal+math.sin(a*math.tau/12)*side)) for a in range(12)]
        if previous is not None:
            for a in range(12):
                bm.faces.new((previous[a],previous[(a+1)%12],ring[(a+1)%12],ring[a]))
        previous,old_tangent=ring,tangent
    for face in bm.faces:
        face.material_index=1
    guide.add_cyl(bm,.029,.037,8,Matrix.Translation((.17,0,.905)))
    guide.add_cyl(bm,.017,.025,12,Matrix.Translation((.17,0,.929)))
    guide.add_cyl(bm,.017,.027,12,Matrix.Translation(dest+Vector((.012,0,0)))@Matrix.Rotation(math.pi/2,4,"Y"))
    lance=finish("suctionLance",bm,"disp_steel_mat",objs["drumShell"])
    lance.data.materials.append(bpy.data.materials["cart_Overmolded rubber"])
    bpy.ops.object.select_all(action="DESELECT")

