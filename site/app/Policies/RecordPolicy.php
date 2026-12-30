<?php

namespace App\Policies;

use App\Models\User;

class RecordPolicy
{
    /** «Может управлять чужими записями» — право content.manage (App\Support\Permissions). */
    private function canManage(User $u): bool
    {
        return $u->canManageContent();
    }

    public function viewAny(User $u): bool
    {
        return true;
    }

    public function view(User $u, $record): bool
    {
        return true;
    }

    public function create(User $u): bool
    {
        return true;
    }

    public function update(User $u, $record): bool
    {
        if ($this->canManage($u)) {
            return true;
        }

        return (int) $record->created_by === (int) $u->id;
    }

    public function delete(User $u, $record): bool
    {
        // Удалять могут только админ и мастер.
        return $this->canManage($u);
    }
}
