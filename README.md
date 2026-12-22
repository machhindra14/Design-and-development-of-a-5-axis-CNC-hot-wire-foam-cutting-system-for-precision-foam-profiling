# Hot-Wire CAM (XYUV)
    python -m venv venv
    venv\Scripts\activate        (Windows)   |   source venv/bin/activate  (Linux/macOS)
    pip install -r requirements.txt
    python -m tests.test_dxf_importer ; python -m tests.test_import_robustness
    python -m tests.test_matching     ; python -m tests.test_toolpath
    python main.py

core/   dxf_importer.py  profile_processing.py  matching.py            (Milestones 1-2)
        machine_config.py  toolpath.py  toolpath_validation.py         (Milestone 3)
gui/    main_window.py  plot_canvas.py  matching_panel.py  pairs_table.py
        machine_panel.py  toolpath_canvas.py  toolpath_table.py
Try:    sample_dxf/left_house.dxf + sample_dxf/right_house_dense.dxf

!! Machine defaults (travel 0-300 mm, tower spacing 400 mm, max feed 1000 mm/min, resolution 0.0125 mm)
!! are PLACEHOLDERS. Edit them in the "Machine & toolpath" panel and use "Save config..." to keep them.
